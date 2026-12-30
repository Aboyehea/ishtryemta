#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build.py — يولّد index.html (و sitemap.xml) من products.json.
الاستخدام:  python3 build.py
المصدر الوحيد للبيانات هو products.json — لا أسعار ولا روابط هنا.
التصميم: هوية كحلي #0a2540 + ذهبي #e8a90c، RTL، خطا Cairo + IBM Plex Sans Arabic — شريط تصنيفات أفقي، كروت مبسطة (سعر واحد + زر شراء + شارة حكم)، المقارنة الكاملة في صفحة المنتج.
"""
import json, hashlib, html, os, re, sys
from datetime import datetime, timezone
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "products.json")
CONFIG = os.path.join(HERE, "config.json")
PARTNERS_FILE = os.path.join(HERE, "partners.json")
AFFILIATE_FILE = os.path.join(HERE, "affiliate-data.json")
OUT_PARTNERS = os.path.join(HERE, "partners.html")
OUT_HTML = os.path.join(HERE, "index.html")
OUT_SITEMAP = os.path.join(HERE, "sitemap.xml")
OUT_ROBOTS = os.path.join(HERE, "robots.txt")
OUT_SW = os.path.join(HERE, "sw.js")
# Homepage catalogue data: a separate file, never inlined into index.html
# (2026-12-19, speed work). See main().
OUT_DATA = os.path.join(HERE, "products", "catalogue.js")
PRODUCTS_DIR = os.path.join(HERE, "products")
# Search aliases (brands, categories, appliance words). One JSON file shared by
# the site search (inlined below) and the live worker search
# (sync_search_aliases.py copies it into worker/ishtryemta-live.js).
SEARCH_ALIASES = os.path.join(HERE, "search-aliases.json")


def search_groups():
    """Alias groups for search. A missing or unreadable file means no aliases:
    search keeps working exactly as it did, the build never fails over this."""
    try:
        with open(SEARCH_ALIASES, encoding="utf-8") as f:
            return json.load(f).get("groups", [])
    except Exception as e:
        print(f"WARNING: search aliases unavailable ({e}); search runs without them")
        return []
# Host the site is published on. Default is the current GitHub Pages URL;
# a Cloudflare Pages build passes SITE_URL so canonicals, the sitemap and
# the service-worker fallbacks point at the new host.
SITE = (os.environ.get("SITE_URL") or "https://ishtryemta.com/").rstrip("/") + "/"

# Web Push (VAPID) public key — PUBLIC by design, safe to embed in the site JS
# and in the Worker source. The matching private key lives ONLY as a Cloudflare
# Worker secret (VAPID_PRIVATE_KEY) — never in this file or the repo.
VAPID_PUBLIC_KEY = "BMnbDJLpxGorD4jcATEuzUU92Ijes1KIDuwKvs7KHdfVg2jlh4R5LPnBut7MfGmGhIU1YsS9XNXuIF3Xd2rw_QM"

# Google Analytics 4: measurement ID comes ONLY from config.json (ga4_measurement_id).
# Empty/missing = no-op (no tag injected). Never hardcode or invent an ID here.
def load_ga4_id():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        return (cfg.get("ga4_measurement_id") or "").strip()
    except (FileNotFoundError, json.JSONDecodeError):
        return ""

# Third-party libraries are NOT removed, only moved (owner decision 2026-12-19):
# gtag.js and adsbygoogle.js used to download and run during the paint, where
# they cost about a second of main-thread time on a phone. They now load once
# the page is interactive. The inline gtag queue stays at parse time, so events
# fired before the library arrives are queued and sent when it loads.
def _deferred_tag_loader(js_body):
    return ("<script>(function(){var started=false;function load(){if(started)return;started=true;" + js_body + "}"
            "function later(){if(\"requestIdleCallback\" in window)requestIdleCallback(load,{timeout:2000});"
            "else setTimeout(load,800);}"
            "if(document.readyState===\"complete\")later();else window.addEventListener(\"load\",later);"
            "setTimeout(load,4000);})();</script>")

def ga4_snippet(ga4_id):
    if not ga4_id:
        return ""
    if not re.fullmatch(r"G-[A-Z0-9]{6,}", ga4_id):
        print(f"WARNING: config ga4_measurement_id {ga4_id!r} is not a valid GA4 ID — tag skipped")
        return ""
    queue = (f'<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}'
             f'gtag("js",new Date());gtag("config","{ga4_id}");</script>')
    body = (f'var s=document.createElement("script");s.async=true;'
            f's.src="https://www.googletagmanager.com/gtag/js?id={ga4_id}";document.head.appendChild(s);')
    return queue + _deferred_tag_loader(body)

# Cloudflare Web Analytics: free, cookieless page-view + referrer counting.
# Token comes ONLY from config.json (cf_web_analytics_token). Empty = no-op.
def load_cfwa_token():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        return (cfg.get("cf_web_analytics_token") or "").strip()
    except (FileNotFoundError, json.JSONDecodeError):
        return ""

def cfwa_snippet(token):
    if not token:
        return ""
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        print(f"WARNING: config cf_web_analytics_token {token!r} is not a 32-hex token - beacon skipped")
        return ""
    return ("<!-- Cloudflare Web Analytics --><script type='module' "
            "src='https://static.cloudflareinsights.com/beacon.min.js' "
            "data-cf-beacon='{\"token\": \"" + token + "\"}'></script>"
            "<!-- End Cloudflare Web Analytics -->")

# Google AdSense: publisher client ID comes ONLY from config.json
# (adsense_client_id). Empty/missing = no-op (no tag injected). The ID is public:
# it is the same ca-pub- value the AdSense code snippet shows in the account.
def load_adsense_id():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        return (cfg.get("adsense_client_id") or "").strip()
    except (FileNotFoundError, json.JSONDecodeError):
        return ""

def adsense_snippet(client_id):
    if not client_id:
        return ""
    if not re.fullmatch(r"ca-pub-\d{16}", client_id):
        print(f"WARNING: config adsense_client_id {client_id!r} is not a valid AdSense client ID — tag skipped")
        return ""
    # AdSense stays at parse time ON PURPOSE (2026-12-19): loading it late made
    # the ad slot appear after the page had painted, which pushed <main> down and
    # turned CLS 0 into 0.88 — a worse trade than the main-thread time it saved.
    # gtag.js is deferred (no visual effect); the ad library is not.
    return (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={client_id}"\n'
            f'        crossorigin="anonymous"></script>')

# Ad units (2026-12-20). The loader above only loads the library; a page shows
# an ad only where an <ins class="adsbygoogle"> unit sits. Slot IDs come from
# config.json, because AdSense issues them per ad unit created in the account
# and the account is still under review, so both keys ship empty: with no slot
# there is no unit, no request and nothing that can break.
def load_adsense_slots():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    out = {}
    for key in ("adsense_slot_product_top", "adsense_slot_product_bottom",
                "adsense_slot_home", "adsense_slot_category"):
        v = str(cfg.get(key) or "").strip()
        out[key] = v if re.fullmatch(r"\d{6,20}", v) else ""
    return out


def ad_unit(client_id, slot_id, kind="", wrap_id=""):
    """One responsive AdSense unit. Empty client or slot = empty string, which
    is what keeps the page whole until the account is approved."""
    if not client_id or not slot_id:
        return ""
    ins = (f'<ins class="adsbygoogle" style="display:block" data-ad-client="{client_id}" '
           f'data-ad-slot="{slot_id}" data-ad-format="auto" data-full-width-responsive="true"></ins>')
    idattr = f' id="{wrap_id}"' if wrap_id else ""
    if os.environ.get("ADS_PREVIEW") == "1":
        # Local preview only, never a real build: shows where the unit sits.
        return (f'<div class="ad-wrap ad-preview"{idattr}>{ins}'
                f'<p class="ad-ph">مكان إعلان AdSense — {html.escape(kind)} (بيتفعّل لما الحساب يتوافق عليه)</p></div>')
    return f'<div class="ad-wrap"{idattr}>{ins}</div>'


# AdSense units, shared by every page type (2026-12-20). One push per <ins>,
# and the wrapper only opens when AdSense says the unit filled, so a slot that
# does not serve leaves no hole and no gap.
AD_PUSH = """<script>
(function(){
  var units = document.querySelectorAll(".ad-wrap ins.adsbygoogle");
  if (!units.length) return;
  units.forEach(function(ins){
    try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch(e){}
    var tries = 0;
    var t = setInterval(function(){
      tries++;
      var st = ins.getAttribute("data-ad-status");
      if (st === "filled") { ins.parentNode.setAttribute("data-filled", ""); clearInterval(t); }
      else if (st === "unfilled" || tries > 20) { clearInterval(t); }
    }, 400);
  });
})();
</script>"""

# Brand detection for JSON-LD: keyword in the Arabic product name -> schema.org brand.
# First match wins. No match = brand omitted (never invented).
BRANDS = [
    ("سامسونج", "Samsung"), ("ريدمي", "Xiaomi"), ("شاومي", "Xiaomi"),
    ("إنفينكس", "Infinix"), ("ريلمي", "Realme"), ("هونر", "Honor"),
    ("يونيون إير", "Unionaire"), ("فريش", "Fresh"), ("زانوسي", "Zanussi"),
    ("هاير", "Haier"), ("فيليبس", "Philips"), ("تورنيدو", "Tornado"),
    ("أوليمبيك", "Olympic Electric"), ("باناسونيك", "Panasonic"),
    ("كاسيو", "Casio"), ("أديداس", "Adidas"), ("لاتافا", "Lattafa"),
    ("مورا", "Mora"), ("بامبرز", "Pampers"), ("جونسون", "Johnson's"),
    ("سيرافي", "CeraVe"), ("غارنييه", "Garnier"), ("مايبيلين", "Maybelline"),
    ("نايك", "Nike"), ("إتش بي", "HP"), ("لينوفو", "Lenovo"),
    ("سوني", "Sony"), ("جي بي إل", "JBL"), ("بوش", "Bosch"),
    ("توتال", "Total"), ("يورك", "York"), ("زد تي إي", "ZTE"),
    ("إل سي وايكيكي", "LC Waikiki"),
]

def brand_of(name):
    for kw, brand in BRANDS:
        if kw in name:
            return brand
    return None


# ---- Brand for the JSON-LD, from the catalogue's own two fields (2026-12-21)
# Search Console's merchant listings report came back for products with no
# global identifier: the narrow list above missed most of the catalogue. The
# catalogue does know the brand for most products, in two places it already
# carries: the product id opens with the brand as a Latin token
# («toshiba-fridge-gr-…», «anker-soundcore-…»), and the Arabic name carries it
# as a word («ثلاجة توشيبا», «عطر لطافة»). Both are read here.
#
# A name matches only on a whole word, so «مورا» cannot fire inside a longer
# word; the id matches only on its first token, so «2-5hp» in a treadmill id is
# never read as HP and «galaxy-7-running-shoes» is never read as Samsung. Where
# neither field names a brand, no brand is emitted at all: Google's rule for
# product identifiers is to leave the field out rather than guess, and a
# product that carries no brand in our data must not carry a made-up one in the
# markup.
BRAND_AR = {
    "Samsung": ("سامسونج",),
    "Xiaomi": ("شاومي", "ريدمي", "ريدمى"),
    "Honor": ("هونر",),
    "Infinix": ("إنفينكس", "إنفينيكس"),
    "Oppo": ("أوبو",),
    "Realme": ("ريلمي",),
    "Tecno": ("تكنو",),
    "Vivo": ("فيفو",),
    "Huawei": ("هواوي",),
    "Apple": ("آبل", "ابل"),
    "Toshiba": ("توشيبا",),
    "LG": ("إل جي",),
    "Fresh": ("فريش",),
    "Zanussi": ("زانوسي",),
    "Beko": ("بيكو",),
    "Chef": ("شيف",),
    "Haier": ("هاير",),
    "Sharp": ("شارب",),
    "Ariston": ("أريستون",),
    "Carrier": ("كاريير",),
    "Midea": ("ميديا",),
    "Unionaire": ("يونيون إير",),
    "Tornado": ("تورنيدو",),
    "Olympic Electric": ("أوليمبيك",),
    "Bosch": ("بوش",),
    "Philips": ("فيليبس",),
    "Tefal": ("تيفال",),
    "Braun": ("براون",),
    "Kenwood": ("كينوود",),
    "Black+Decker": ("بلاك أند ديكر",),
    "Sokany": ("سوكاني",),
    "Global": ("جلوبال",),
    "Universal": ("يونيفرسال",),
    "Asus": ("أسوس",),
    "Dell": ("ديل",),
    "Lenovo": ("لينوفو",),
    "HP": ("إتش بي",),
    "Microsoft": ("مايكروسوفت",),
    "Sony": ("سوني", "بلايستيشن"),
    "JBL": ("جي بي إل",),
    "Anker": ("أنكر", "ساوندكور"),
    "Joyroom": ("جوي روم",),
    "Casio": ("كاسيو",),
    "Nike": ("نايك",),
    "Adidas": ("أديداس",),
    "Puma": ("بوما",),
    "Lattafa": ("لطافة",),
    "Rasasi": ("رصاصي",),
    "L'Oréal": ("لوريال",),
    "Garnier": ("غارنييه",),
    "CeraVe": ("سيرافي",),
    "Maybelline": ("مايبلين",),
    "Johnson's": ("جونسون",),
    "Pampers": ("بامبرز",),
    "Molfix": ("مولفيكس",),
    "Fine Baby": ("فاين بيبي",),
    "Dermaelle": ("ديرمايل",),
    "Eva": ("إيفا",),
    "La Roche-Posay": ("لاروش بوزيه",),
    "Mora": ("مورا",),
    "Bissell": ("بيسيل",),
    "Karcher": ("كارشر",),
    "Hikvision": ("هيكفيجن",),
    "TP-Link": ("تابو",),
    "Yesido": ("يسيدو",),
    "Logitech": ("لوجيتك",),
    "Nintendo": ("نينتندو",),
    "Grouhy": ("جروهي",),
    "Evolve": ("إيفولف",),
    "Hisense": ("هايسنس",),
    "Skyline": ("سكاي لاين",),
    "Mijia": ("ميجيا",),
    "Orca": ("أوركا",),
    "Wiwu": ("ويوو",),
    "Fekra": ("فكرة",),
    "Akane": ("أكان",),
    "SportQ": ("سبورت كيو",),
    "Hulk": ("هالك",),
    "Faveline": ("فافلين",),
    "Defenscalp": ("ديفينسكالب",),
    "Panasonic": ("باناسونيك",),
    "York": ("يورك",),
    "ZTE": ("زد تي إي",),
}

# First token of a product id -> brand. Only the first token, because later
# tokens are model codes and units («…-2-5hp-motor», «…-1080p»).
BRAND_ID = {
    "samsung": "Samsung", "honor": "Honor", "toshiba": "Toshiba",
    "infinix": "Infinix", "xiaomi": "Xiaomi", "redmi": "Xiaomi",
    "fresh": "Fresh", "oppo": "Oppo", "lg": "LG", "realme": "Realme",
    "lenovo": "Lenovo", "asus": "Asus", "dell": "Dell", "casio": "Casio",
    "haier": "Haier", "adidas": "Adidas", "hp": "HP", "total": "Total",
    "beko": "Beko", "chef": "Chef",
    "playstation": "Sony", "iphone": "Apple", "apple": "Apple",
    "soundcore": "Anker", "anker": "Anker", "cerave": "CeraVe",
    "lattafa": "Lattafa", "ariston": "Ariston", "dermaelle": "Dermaelle",
    "nike": "Nike", "zanussi": "Zanussi", "philips": "Philips",
    "bosch": "Bosch", "loreal": "L'Oréal", "rasasi": "Rasasi",
    "sokany": "Sokany", "pampers": "Pampers", "kenwood": "Kenwood",
    "tecno": "Tecno", "vivo": "Vivo", "huawei": "Huawei",
    "tornado": "Tornado", "maybelline": "Maybelline", "mora": "Mora",
    "sony": "Sony", "jbl": "JBL", "braun": "Braun", "joyroom": "Joyroom",
    "hisense": "Hisense", "carrier": "Carrier", "olympic": "Olympic Electric",
    "garnier": "Garnier", "johnsons": "Johnson's", "unionair": "Unionaire",
    "xbox": "Microsoft", "tefal": "Tefal", "70mai": "70mai", "hulk": "Hulk",
    "sharp": "Sharp", "microsoft": "Microsoft", "nintendo": "Nintendo",
    "logitech": "Logitech", "puma": "Puma", "areon": "Areon",
    "cellularline": "Cellularline", "bipow": "Bipow", "skyline": "Skyline",
    "arion": "Arion", "midea": "Midea", "molfix": "Molfix",
    "bissell": "Bissell", "karcher": "Karcher", "hikvision": "Hikvision",
    "tapo": "TP-Link", "yesido": "Yesido", "mijia": "Mijia",
    "orca": "Orca", "wiwu": "Wiwu", "fekra": "Fekra", "akane": "Akane",
    "superdrive": "SuperDrive", "grouhy": "Grouhy", "evolve": "Evolve",
    "sportq": "SportQ", "eva": "Eva", "favelin": "Faveline",
    "defenscalp": "Defenscalp", "elvive": "L'Oréal", "global": "Global",
    "universal": "Universal", "fine": "Fine Baby", "panasonic": "Panasonic",
    "york": "York", "zte": "ZTE",
}

# Arabic letters are folded the same way the site's own search folds them
# (hamza forms to alef, ة to ه, ى to ي), so one written form matches every way
# the catalogue spells it.
_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي",
                          "ة": "ه", "ـ": ""})


def _ar_words(text):
    t = (text or "").translate(_AR_FOLD)
    t = re.sub(r"[^\w\s]+", " ", t)
    return t.split()


def _brand_forms():
    forms = []
    for brand, spellings in BRAND_AR.items():
        for spelling in spellings:
            forms.append((tuple(_ar_words(spelling)), brand))
    forms.sort(key=lambda f: -len(f[0]))
    return forms


BRAND_FORMS = _brand_forms()


def _has_words(words, seq):
    n = len(seq)
    if not n or n > len(words):
        return False
    return any(tuple(words[i:i + n]) == seq for i in range(len(words) - n + 1))


# A case, a cover, a charger: the phone maker's name in such a name says what
# the item FITS, not who made it, and Google's product data forbids passing an
# OEM brand as the brand of a compatible product. Those names get no brand
# rather than the phone maker's.
ACCESSORY_HEADS = {"كفر", "جراب", "غطاء", "حافظه", "حافظة", "سكرين", "فيلم",
                   "شاحن", "كابل", "وصله", "وصلة", "ستاند", "حامل"}
PHONE_MAKERS = {"Samsung", "Apple", "Xiaomi", "Honor", "Oppo", "Realme",
                "Infinix", "Vivo", "Tecno", "Huawei"}


def product_brand(name, pid=""):
    """The brand the catalogue itself states for this product, or None."""
    words = _ar_words(name)
    brand = None
    for seq, cand in BRAND_FORMS:
        if _has_words(words, seq):
            brand = cand
            break
    if brand is None:
        brand = BRAND_ID.get((pid or "").split("-")[0].strip().lower())
    if brand in PHONE_MAKERS and words and words[0] in ACCESSORY_HEADS:
        return None
    return brand


# Google's product data allows at most 50 characters in the id/sku field, and
# no whitespace. Product ids are already Latin slugs; the long ones (261 of
# 971 on 2026-12-21, up to 93 characters) were what Search Console flagged.
SKU_MAX = 50


def sku_of(pid):
    """The catalogue's own identifier, inside Google's 50-character limit.
    A short id is emitted unchanged, so a sku Google has already read never
    moves; a long one is cut at a word boundary and given a short hash of the
    whole id, which keeps every sku unique and stable."""
    if len(pid) <= SKU_MAX:
        return pid
    digest = hashlib.sha1(pid.encode("utf-8")).hexdigest()[:8]
    stem = pid[:SKU_MAX - 9]
    cut = stem.rfind("-")
    if cut >= 20:
        stem = stem[:cut]
    return stem + "-" + digest


# Google's merchant data allows at most 150 characters in the product
# "name" field; longer catalogue names were flagged 2026-12-22
# (invalid string length in "name"). The page itself keeps the full
# name; only the structured-data name is cut at a word boundary.
LD_NAME_MAX = 150


def ld_name(name):
    name = (name or "").strip()
    if len(name) <= LD_NAME_MAX:
        return name
    cut = name[:LD_NAME_MAX].rfind(" ")
    return name[:cut].rstrip(" —-") if cut >= 40 else name[:LD_NAME_MAX]


def short_name(p):
    """Brand + model, without the variant tail and the connection bracket:
    «آبل آيفون 18 برو» out of «آبل آيفون 18 برو (5G) — 12 جيجا رام + ...».
    The searched phrase has to be short enough to survive a truncated title."""
    name = (p.get("name") or "").strip()
    head = name.split("—")[0].strip()
    if "(" in head:
        head = head.split("(")[0].strip() or head
    return head or name


# ---- Index policy helpers (2026-12-20) -----------------------------------
# The model key answers «are these two pages the same product?». The brand word,
# the Arabic/Latin spelling and the spacing are normalised first: «ريلمي C85
# برو» and «ريلمي C85 Pro» are one model, not two.
MODEL_WORDS = (("برو", "pro"), ("بلس", "plus"), ("ماكس", "max"),
               ("ألترا", "ultra"), ("الترا", "ultra"), ("لايت", "lite"),
               ("نوت", "note"), ("ايدج", "edge"), ("فولد", "fold"),
               ("فليب", "flip"), ("جالاكسي", " "))

def model_key(p):
    s = short_name(p).replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ى", "ي").replace("ة", "ه")
    for kw, _b in BRANDS:
        s = s.replace(kw, " ")
    for a, b in MODEL_WORDS:
        s = s.replace(a, b)
    s = s.lower()
    s = re.sub(r"[^0-9a-z\u0621-\u064A]+", " ", s)
    return " ".join(s.split())

# Colour words carry no product difference: «أسود» and «أزرق فاتح» are the same
# phone with the same RAM and storage, so they are one page to a shopper and to
# Google. Every other word in the name counts, including «(4G)» vs «(5G)», the
# RAM, the storage and a laptop's CPU - those are different products at
# different prices and keep their own pages.
COLOR_WORDS = {"اسود", "ابيض", "ازرق", "اخضر", "رمادي", "فضي", "فضى", "ذهبي",
               "ذهبى", "بنفسجي", "وردي", "احمر", "بيج", "تيتانيوم", "كحلي",
               "موف", "سماوي", "برتقالي", "جرافيت", "فاتح", "غامق", "داكن",
               "جري", "شامبانيا", "متعدد", "الالوان", "الوان", "سيلفر", "oak",
               "ازرق", "بينك", "نبيتي", "زيتي", "كريمي"}

def variant_key(p):
    s = (p.get("name") or "").replace("أ", "ا").replace("إ", "ا")
    s = s.replace("آ", "ا").replace("ى", "ي").replace("ة", "ه").lower()
    toks = [t for t in re.split(r"[^0-9a-z\u0621-\u064A]+", s) if t]
    return (p.get("category"), " ".join(t for t in toks if t not in COLOR_WORDS))

def _pick(seed, options):
    """Deterministic variation: the same page always reads the same way, and
    two products with different ids read differently. Never random, so a
    rebuild never rewrites the text of a page Google already indexed."""
    return options[sum(ord(c) for c in str(seed)) % len(options)]

# ---- SEO 2026-12-17: titles/descriptions follow the words Egyptians actually
# type into Google, checked against Google autocomplete (hl=ar, gl=eg):
# «سعر <منتج> في مصر», «سعر <منتج> اليوم», «سعر <منتج> في مصر النهاردة».
# The searched phrase goes FIRST so a truncated title still matches the query;
# the price and the brand ride along only while they fit.
BRAND_SUFFIX = " | اشتري إمتى"
TITLE_MAX = 60

def product_seo_title(p, low, low_store_label=""):
    """Each page targets one of the phrases people actually type for that
    product, chosen deterministically per product, so the site covers
    «سعر X في مصر», «أرخص سعر X النهارده» and «سعر X من <متجر>» without every
    page saying the same thing. If the chosen phrase is too long for a result
    snippet it steps down to the plain phrase with the price, which also keeps
    two variants of the same model from sharing one title."""
    short = short_name(p)
    store = low_store_label or ""
    price = f"{low:,} جنيه" if low is not None else ""
    opts = []
    if low is not None and store:
        opts = [
            f"سعر {short} في مصر {price} — {store}",
            f"أرخص سعر {short} النهارده — {price} على {store}",
            f"سعر {short} من {store} في مصر — {price}",
        ]
    elif low is not None:
        opts = [
            f"سعر {short} في مصر — {price}",
            f"أرخص سعر {short} النهارده — {price}",
        ]
    else:
        opts = [f"سعر {short} في مصر — مقارنة أسعار المتاجر"]

    ladder = [_pick(p["id"] + p["name"], opts),
              f"سعر {short} في مصر {price}".strip(),
              f"سعر {short} في مصر"]
    base = next((c for c in ladder if len(c) <= TITLE_MAX), None)
    if base is None:
        tail = f" {price}" if price else ""
        room = TITLE_MAX - len("سعر  في مصر") - len(tail)
        nm = short
        while len(nm) > 8 and len(nm) > room:
            nm = nm.rsplit(" ", 1)[0] if " " in nm else nm[:-1]
        base = f"سعر {nm} في مصر{tail}"
    # Two colour/variant variants of one model would otherwise share a title
    # once the price tail no longer fits: the variant word separates them.
    name = p.get("name") or ""
    if "—" in name and len(base) < TITLE_MAX:
        variant = name.split("—")[-1].strip()
        if variant and len(base) + len(variant) + 3 <= TITLE_MAX:
            base += f" — {variant}"
    if len(base) + len(BRAND_SUFFIX) <= TITLE_MAX:
        base += BRAND_SUFFIX
    return base


def product_seo_desc(p, low, low_store_label):
    """Answer-first description: the price, the store and the check date, in a
    sentence built from this product's own numbers (not a fixed paragraph with
    the name swapped)."""
    short = short_name(p)
    spec = (p.get("spec") or "").strip()
    if len(spec) < 12 or spec.lower() in (p.get("name") or "").lower():
        spec = ""  # a spec that just repeats the model adds nothing
    latest = product_latest_check(p)
    checked = (f"آخر تحديث {latest.day} {AR_MONTHS[f'{latest.month:02d}']}."
               if latest else "")
    if low is not None:
        on = f" على {low_store_label}" if low_store_label else ""
        opts = [
            f"{short} بـ{low:,} جنيه{on} النهارده. {checked} قارن المتاجر قبل ما تدفع.",
            f"أرخص سعر لـ{short} النهارده {low:,} جنيه{on}. {checked} شوف المقارنة كاملة.",
            f"سعر {short} في مصر {low:,} جنيه{on}. {checked} {spec}",
        ]
    else:
        opts = [f"سعر {short} في مصر — قارن أسعار المتاجر قبل ما تدفع. {spec}"]
    desc = _pick(p["id"] + "d", opts).strip()
    if desc[-1:] not in ("." , "…", "!", "؟"):
        desc += "."
    if len(desc) > 160:
        desc = desc[:157].rsplit(" ", 1)[0] + "…"
    return desc


def product_intro(p, low, low_store_label, drop, cat_txt):
    """The block of text under the product. Every sentence carries a fact from
    this product's own data: what it is, the cheapest confirmed price and the
    store it is on, how far the most expensive store is, whether the price
    fell, and the editorial verdict with its own reason."""
    short = html.escape(short_name(p))
    raw_spec = (p.get("spec") or "").strip()
    if len(raw_spec) < 12 or raw_spec.lower() in (p.get("name") or "").lower():
        raw_spec = ""
    spec = html.escape(raw_spec)
    latest = product_latest_check(p)
    when = (f"{latest.day} {AR_MONTHS[f'{latest.month:02d}']} {latest.year}"
            if latest else "")
    fresh = tracked_fresh(p)
    prices = sorted(r["price"] for r in fresh)
    parts = []

    if spec:
        parts.append(_pick(p["id"] + "w", [
            f"{short} من {cat_txt}، {spec}.",
            f"{short}: {spec}، وده من {cat_txt}.",
        ]))
    else:
        parts.append(f"{short} من {cat_txt}.")

    if low is not None:
        on = f" على {html.escape(low_store_label)}" if low_store_label else ""
        today = [f"أرخص سعر ليه النهارده {fmt_price(low)} جنيه{on}."]
        if when:
            today = [
                f"أرخص سعر ليه النهارده {fmt_price(low)} جنيه{on}، وآخر تحديث للسعر يوم {when}.",
                f"النهارده أرخص سعر ليه {fmt_price(low)} جنيه{on}، والسعر ده من آخر تحديث يوم {when}.",
            ]
        parts.append(_pick(p["id"] + "p", today))

    # SHIPPING TO EGYPT (2026-12-20): a row carries shipping only when the
    # destination was set to Egypt on the store's own site and the cost was
    # read there. AliExpress rows proved it in the cart, so the page says the
    # delivery is free rather than leaving the reader to discover it.
    for r in fresh:
        sh = r.get("shipping") or {}
        if sh.get("to") == "EG" and sh.get("free"):
            label = STORE_LABELS.get(r["store"], r["store"])
            when2 = ""
            chk = sh.get("checked") or ""
            if chk:
                try:
                    _d = datetime.strptime(chk, "%Y-%m-%d")
                    when2 = f"{_d.day} {AR_MONTHS[f'{_d.month:02d}']} {_d.year}"
                except Exception:
                    when2 = chk
            tail = f" (اتأكدنا منه يوم {when2})" if when2 else ""
            parts.append(f"التوصيل لمصر مجاني على {label}{tail}.")
            break

    if len(prices) >= 2:
        diff = int(round(prices[-1] - prices[0]))
        parts.append(_pick(p["id"] + "c", [
            f"بينه وبين أغلى متجر فرق {diff:,} جنيه، و{len(prices)} متاجر عندها سعر للمنتج ده.",
            f"أغلى متجر بيبيعه بـ{fmt_price(prices[-1])} جنيه، يعني فرق {diff:,} جنيه عن أرخص واحد.",
        ]))
    elif len(prices) == 1:
        parts.append("المنتج ده متاح في متجر واحد دلوقتي. بص على الشحن قبل ما تقرر.")

    if drop:
        parts.append(f"سعره نزل {drop:g}% عن أول سعر شفناه للمنتج ده.")

    # Three states (2026-12-19): buy, wait, and no verdict at all. A product we
    # carry a price for but cannot recommend - its only price sits at a store
    # that earns nothing - must not be dressed up as «استنى».
    if p.get("verdict") in ("buy", "wait"):
        verdict_txt = "اشتري دلوقتي" if p["verdict"] == "buy" else "استنى"
        parts.append(f"الخلاصة: {verdict_txt} — {html.escape(p['verdict_reason'].rstrip('.'))}.")
    else:
        note = null_verdict_note(p).rstrip(".")
        parts.append(html.escape(note) + "." if note else "شوف السعر فوق وقارن قبل ما تشتري.")

    return ('<h2 class="ask">سعر ' + html.escape(short_name(p)) + ' في مصر</h2>'
            '<p class="answer">' + " ".join(parts) + '</p>')

def validate(data):
    """AUTO-SEO guard: a product without title/description/price/URL must never ship.
    Returns (errors, warnings). Errors abort the build; warnings are printed."""
    errors, warnings = [], []
    cat_ids = {c["id"] for c in data["categories"]}
    ids = set()
    for p in data["products"]:
        pid = p.get("id") or "(no id)"
        if pid in ids:
            errors.append(f"{pid}: duplicate id")
        ids.add(pid)
        if not p.get("name"):
            errors.append(f"{pid}: missing name (title)")
        if not p.get("spec"):
            errors.append(f"{pid}: missing spec (description)")
        if p.get("category") not in cat_ids:
            errors.append(f"{pid}: unknown category {p.get('category')!r}")
        if not p.get("retailers"):
            errors.append(f"{pid}: no retailers at all")
            continue
        prices = [r["price"] for r in p["retailers"]
                  if r.get("store") not in NON_PAYING_STORES
                  and isinstance(r.get("price"), (int, float)) and r["price"] > 0]
        if not prices:
            if any(isinstance(r.get("price"), (int, float)) and r["price"] > 0
                   for r in p["retailers"]):
                # Only non-paying stores carry a price: the page ships with no
                # price and no verdict rather than borrowing a number we do not
                # earn on.
                warnings.append(f"{pid}: no price from a store that pays us")
            elif not any(r.get("store") == "amazon" for r in p["retailers"]):
                # An Amazon row carries no price by owner rule (2026-12-17):
                # the page shows the tagged «شوف السعر على أمازون»
                # button instead. A product whose only row is Amazon is
                # therefore complete, not broken - three of them were added on
                # 2026-12-19 for products the owner picked himself.
                errors.append(f"{pid}: no price at all")
        if not any(r.get("url") for r in p["retailers"]):
            errors.append(f"{pid}: no retailer URL at all")
        v = p.get("verdict")
        if v not in ("buy", "wait", None):
            errors.append(f"{pid}: unknown verdict {v!r} (buy, wait or null)")
        if v in ("buy", "wait") and not p.get("verdict_reason"):
            errors.append(f"{pid}: missing verdict_reason")
        # The markup now carries every row the page shows, not only tracked
        # ones, so the warning must ask the same question the markup asks.
        if shown_lowest(p) is None:
            warnings.append(f"{pid}: no fresh in-stock price from a paying store (page ships without price offers in JSON-LD)")
        if not p.get("image"):
            warnings.append(f"{pid}: no product image")
    return errors, warnings

NON_PAYING_STORES = {"raneen", "sharafdg", "carrefour"}

# OWNER RULE 2026-12-21 (evening): a store that pays us nothing on Egyptian
# orders must never take a click. Noon's affiliate programme covers the UAE and
# Saudi Arabia only, so a noon click earns zero: its price stays on the page as
# information, but its name is plain text, never a link.
NO_PAY_EGYPT = {"noon"}

# OWNER DECISION 2026-12-21 20:48: noon is information only until we establish
# whether it pays in Egypt. With this flag off, a noon row keeps its name and
# its price on every page but takes no click: no buy button and no store-name
# link. Flip it to True and the noon buy path comes back exactly as it was -
# nothing else in the build depends on it.
NOON_BUY_ENABLED = False

# OWNER DECISION 2026-12-21 20:48: «وفّر X جنيه» and «نزل X%» stay exactly as they
# were. A threshold that hid small differences was added here and then removed
# at his instruction: the difference is stated as it is, whatever its size.

# Dollar-priced stores (2026-12-21). Their product feeds carry Admitad
# campaign links, and the prices are USD: the row stores an EGP figure
# converted at a stated rate, and every surface that shows it must say so.
# The price refresh skips these rows (check_prices.py) so a converted number
# can never be overwritten by the dollar figure the store serves.
FOREIGN_USD_STORES = {
    "noracora": "https://qwpeg.com/",
    "stylewe": "https://codeaven.com/",
    "justfashionnow": "https://rzekl.com/",
}

# Dollar-priced stores (2026-12-21). Their product feeds carry Admitad
# campaign links, and the prices are USD: the row stores an EGP figure
# converted at a stated rate, and every surface that shows it must say so.
# The price refresh skips these rows (check_prices.py) so a converted number
# can never be overwritten by the dollar figure the store serves.
FOREIGN_USD_STORES = {
    "noracora": "https://qwpeg.com/",
    "stylewe": "https://codeaven.com/",
    "justfashionnow": "https://rzekl.com/",
}

# Dollar-priced stores (2026-12-21). Their product feeds carry Admitad
# campaign links, and the prices are USD: the row stores an EGP figure
# converted at a stated rate, and every surface that shows it must say so.
# The price refresh skips these rows (check_prices.py) so a converted number
# can never be overwritten by the dollar figure the store serves.
FOREIGN_USD_STORES = {
    "noracora": "https://qwpeg.com/",
    "stylewe": "https://codeaven.com/",
    "justfashionnow": "https://rzekl.com/",
}

STORE_LABELS = {
    "jumia": "جوميا",
    "amazon": "أمازون",
    "noon": "نون",
    "raneen": "رنين",
    "sharafdg": "شرف دي جي",
    "carrefour": "كارفور",
    "aliexpress": "علي إكسبريس",
    "noracora": "نوراكورا",
    "stylewe": "ستايلوي",
    "justfashionnow": "جست فاشون ناو",
}

# AMAZON POLICY (owner order 2026-12-17, Amazon.eg Associates ishtryemta-21):
# we must NOT display Amazon prices ourselves, and Amazon must NEVER enter
# cheapest-price, verdict, badge, price-history or price-alert calculations.
# Amazon therefore stays in UNVERIFIED_STORES forever as the price-eligibility
# guard (is_tracked -> False, tracked_fresh/lowest_fresh exclude it); the
# seller ROW still renders below with a tracked buy button and the text
# AMAZON_PRICE_TEXT instead of a price. Do not remove "amazon" here.
UNVERIFIED_STORES = {"amazon"}
# USER DECISION 2026-12-19: only stores that pay us a commission appear in the
# comparison at all - «انا عايز مقارنة بين المتاجر اللي بتدينا عمولة بس، علي
# اكسبريس، نون، امازون، جوميا». Raneen, Sharaf DG and Carrefour have no
# affiliate programme, so their rows are not rendered anywhere a customer
# looks: not on a product page, not on a card. The data stays in products.json
# for the price agent to clean up; this is the display rule, and it is one line
# to reverse if a programme is signed. Noon stays until its answer is in.
AMAZON_TAG = "ishtryemta-21"

# AMAZON VISIBILITY SWITCH (owner order 2026-12-18 18:04 EET: «اخفى اللينكات
# بس متمسهاش علشان نقدر نرجعها بسرعة»): False hides every Amazon row,
# button and link from the whole site (cards, product pages, search) while
# products.json keeps all Amazon rows and the ishtryemta-21 tag untouched.
# 2026-12-19 12:40 EET: the owner approved showing Amazon again as a link-only
# retailer («اه اعرضها»), on Amazon.eg's written terms (cs-reply@amazon.ae,
# 19 Dec 2026): Amazon may sit beside the other retailers, but no Amazon price
# may be shown until Creators API access (10 qualifying sales in 30 days), no
# manually entered prices, no scraping, and no Amazon price history in the
# buy-or-wait verdict. So every product gets an Amazon row, the row says
# AMAZON_PRICE_TEXT and never a number, and nothing price-derived reads it.
SHOW_AMAZON = True
AMAZON_PRICE_TEXT = "شوف السعر على أمازون"
# Disclosure line (owner order 2026-12-19): make clear that an Amazon price,
# when the shopper wants one, is on Amazon itself and never on this site.
AMAZON_NOTE = ('<p>سعر أمازون المرجعي بيظهر في قسم الأسعار المرجعية لما يتفحص، والسعر النهائي على أمازون وقت الشراء.</p>'
               if SHOW_AMAZON else "")

# Jumia's jforce programme hands out one generic shortlink per account, not a
# per-product deep link. A buy path built on it must fall back to the row's own
# product URL or the buyer lands on Jumia's front page instead of the product.
JFORCE_PREFIX = "https://jforce.jumia.com.eg/s/"

def amazon_search_url(p):
    """A tagged Amazon.eg search link for a product we hold no ASIN for.
    Honest by construction: it claims no specific Amazon listing and no
    Amazon price — it sends the shopper to Amazon's own search for the same
    product name, with our Associates tag on the URL. The name keeps its
    model/variant words so the search is narrow."""
    q = (p.get("name") or "").strip()
    return "https://www.amazon.eg/s?k=" + quote_plus(q) + "&tag=" + AMAZON_TAG

def add_amazon_rows(products):
    """Owner order 2026-12-19: Amazon appears on every product, not a subset.
    A product whose data already carries a tagged Amazon.eg product link keeps
    it (direct ASIN link); every other product gets a tagged search link.
    No price is ever attached: Amazon.eg forbids us showing one."""
    direct = search = 0
    for p in products:
        rows = p.setdefault("retailers", [])
        tagged = [r for r in rows
                  if r.get("store") == "amazon" and not r.get("broken")
                  and f"tag={AMAZON_TAG}" in (r.get("affiliate_url") or "")]
        if tagged:
            # count by the link shape, not just the tag: a tagged search URL
            # stored in the data is still a search link, not a product link.
            u = tagged[0].get("affiliate_url") or ""
            if "/dp/" in u or "/gp/product/" in u:
                direct += 1
            else:
                search += 1
            continue
        rows.append({"store": "amazon", "affiliate_url": amazon_search_url(p),
                     "url": None, "price": None, "in_stock": True,
                     "search_link": True})
        search += 1
    return direct, search

def buy_url(r):
    """The URL a customer should actually land on when they click buy.

    OWNER RULE 2026-12-21, absolute: no button on this site may send a customer
    to a store without our affiliate link. So this returns the affiliate link and
    nothing else - the old fallback to the plain product URL, taken when a row's
    only JForce link was the generic shortlink, was exactly the free exit the
    rule forbids. The generic jforce.jumia.com.eg/s/ shortlink is also refused:
    it lands on a Jumia landing page, not on this product, so it is not a buy
    link for a specific item. Three rows hold only that link; they show their
    price with no exit until the mint queue gives them their own.
    """
    if r.get("store") in NO_PAY_EGYPT and not NOON_BUY_ENABLED:
        return ""      # noon: price information only, no click (owner 2026-12-21)
    aff = r.get("affiliate_url") or ""
    if aff.startswith("https://jforce.jumia.com.eg/s/"):
        return ""
    return aff

def is_tracked(r):
    """USER RULE 2026-12-05: a retailer row may only be shown to customers
    when its buy link is tracked. Jumia: jmia.io deep link. Noon: UTM
    affiliate params. Amazon: ?tag=. AliExpress: Admitad rzekl.com link.
    Raneen / Sharaf DG / Carrefour have no
    affiliate programme — untracked, display-only («للعلم فقط»), never
    a buy link, never the lowest price (fixed 2026-12-14: the old
    bool(url) fallback gave them the lowest badge + buy button live).
    AMAZON POLICY 2026-12-17: Amazon prices are never displayed and never
    count toward lowest/verdict/badge/history/alerts, so is_tracked stays
    False for Amazon via UNVERIFIED_STORES. The row itself renders with a
    tracked buy button (tag=ishtryemta-21) and AMAZON_PRICE_TEXT
    instead of a price — see js_products and the product-page price rows."""
    s = r.get("store")
    if s in UNVERIFIED_STORES:
        return False
    aff = r.get("affiliate_url") or ""
    if s == "jumia":
        # USER DECISION 2026-12-17 15:19: jforce.jumia.com.eg is a real Jumia
        # affiliate link (Mohammed's code XvpExpZ) — the old rule only knew
        # jmia.io and threw it away. One caveat: the jforce shortlink is the
        # SAME generic link for every product, so it can only be used when the
        # row also carries its own product URL to send the buyer to (see
        # buy_url). Without a product URL it lands on a generic Jumia page.
        if aff.startswith(JFORCE_PREFIX):
            return bool(r.get("url"))
        return aff.startswith("https://jmia.io/")
    if s == "noon":
        return "utm_medium=AFF5ba6fa48ec76" in aff
    if s == "aliexpress":
        return aff.startswith("https://rzekl.com/")
    if s in FOREIGN_USD_STORES:
        return aff.startswith(FOREIGN_USD_STORES[s])
    if s in FOREIGN_USD_STORES:
        return aff.startswith(FOREIGN_USD_STORES[s])
    if s in FOREIGN_USD_STORES:
        return aff.startswith(FOREIGN_USD_STORES[s])
    if s == "amazon":
        return f"tag={AMAZON_TAG}" in aff
    return False

def tracked_fresh(p):
    """Fresh in-stock rows with a tracked buy link — the only rows a
    customer may ever see or buy through."""
    return [r for r in p.get("retailers", [])
            if not r.get("stale") and not r.get("unavailable")
            and r.get("in_stock", True)
            and not r.get("broken") and is_tracked(r)]

def pageable(p):
    """USER DECISION 2026-12-17: a product gets its own page when it has at
    least one real price from a store we can link to, tracked affiliate link
    or plain store link alike. The tracked-only rule still governs the buy
    path, the «أقل سعر» badge and the verdict; it no longer decides whether a
    page exists. Amazon stays out (UNVERIFIED_STORES: its prices are never
    shown)."""
    for r in p.get("retailers", []):
        if r.get("store") == "amazon":
            # OWNER ORDER 2026-12-19: he picked four Amazon-only products
            # himself (pencils, a protractor, a name-card holder) to put cheap
            # items in front of people. Amazon prices are never displayed, so
            # the page is the tagged link and nothing else - but it is a real
            # page, not a hidden row.
            if r.get("url") and f"tag={AMAZON_TAG}" in (r.get("affiliate_url") or ""):
                return True
            continue
        if r.get("store") in UNVERIFIED_STORES or r.get("broken") or r.get("unavailable"):
            continue
        if not isinstance(r.get("price"), (int, float)) or r["price"] <= 0:
            continue
        if r.get("url") or r.get("affiliate_url"):
            return True
    return False

def norm_price(v):
    """Integral floats (45000.0 from JSON) become 45000 — a price must
    never display as '45,000.0'. Non-integral prices (1993.6) keep decimals."""
    if isinstance(v, float) and v == int(v):
        return int(v)
    return v


def fmt_price(v):
    """Display price: whole pounds. The data keeps the exact value; a shopper
    never sees a price with a fraction of a pound."""
    return f"{int(round(float(norm_price(v)))):,}"


AR_MONTHS = {
    "01": "يناير", "02": "فبراير", "03": "مارس", "04": "أبريل",
    "05": "مايو", "06": "يونيو", "07": "يوليو", "08": "أغسطس",
    "09": "سبتمبر", "10": "أكتوبر", "11": "نوفمبر", "12": "ديسمبر",
}

def ar_date(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} {AR_MONTHS[m]} {y}"

CAIRO_TZ = ZoneInfo("Africa/Cairo")

def _checked_dt(value):
    """Parse a real last_checked value into an Africa/Cairo datetime.
    Accepts an ISO date (2026-12-13), an ISO datetime (naive = Cairo local,
    offset/Z = converted to Cairo so the shown day never slips back), or
    epoch seconds (UTC). Anything missing/unparseable -> None."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, timezone.utc).astimezone(CAIRO_TZ)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=CAIRO_TZ)
    return dt.astimezone(CAIRO_TZ)

def product_latest_check(p):
    """Latest real check time for ONE product: the product-level last_checked
    or any retailer's, whichever is newer. Never a borrowed/global date."""
    candidates = [_checked_dt(p.get("last_checked"))]
    candidates += [_checked_dt(r.get("last_checked")) for r in p.get("retailers", [])]
    return max((c for c in candidates if c is not None), default=None)

def product_checked_ar(p):
    """«اتفحص يوم ...» line for ONE product page, from that product's own
    real check times. No recorded check time -> explicit unknown, never a
    borrowed/global date."""
    latest = product_latest_check(p)
    if latest is None:
        return "آخر تحديث غير معروف"
    return f"اتفحص يوم {latest.day} {AR_MONTHS[f'{latest.month:02d}']} {latest.year}"

def lowest_fresh(p):
    """Lowest price the customer can actually buy at — tracked link only.
    An untracked lower price never counts (it must not be shown)."""
    fresh = [r["price"] for r in tracked_fresh(p)]
    return norm_price(min(fresh)) if fresh else None

def shown_rows(p):
    """Rows a visitor actually sees a price on: a store that pays us, not
    Amazon (no price is ever shown), fresh, in stock, not broken.

    This is the set the page displays, so it is the set the «أقل سعر معروض»
    badge, the cards and the structured data must agree with. It is wider than
    tracked_fresh: a Jumia row whose affiliate link has not been minted yet
    shows its price with a plain store link, and the page must not then claim a
    higher number is the lowest."""
    out = []
    for r in p.get("retailers", []):
        if r.get("store") in NON_PAYING_STORES or r.get("store") == "amazon":
            continue
        if r.get("stale") or r.get("unavailable") or r.get("broken"):
            continue
        if r.get("in_stock", True) is False:
            continue
        if not isinstance(r.get("price"), (int, float)) or r["price"] <= 0:
            continue
        out.append(r)
    return out


def shown_lowest(p):
    """The lowest price the page actually displays, whichever store it is."""
    rows = shown_rows(p)
    return norm_price(min(r["price"] for r in rows)) if rows else None


def null_verdict_note(p):
    """What a page says when it shows a price but has no buy/wait verdict.

    Naming the store is the whole point. «لسه مفيش سعر متتبّع للمنتج ده» printed
    under a visible «2,039 جنيه» reads to a shopper as «مفيش سعر», which is the
    opposite of what the page shows (owner note 2026-12-19). The sentence is
    built here from the row the page actually badges, so it can never name the
    wrong store or drift from the price above it.
    """
    rows = shown_rows(p)
    tracked = [r for r in rows if is_tracked(r)]
    if tracked:
        # A tracked price with no history yet. This sentence has to be built
        # from the data too: 18 pages kept saying «لسه من غير لينك متتبّع»
        # directly above a tracked buy button after the JForce links were
        # wired (2026-12-19).
        cheapest = min(tracked, key=lambda r: r["price"])
        label = STORE_LABELS.get(cheapest["store"], cheapest["store"])
        return (f"سعر {label} النهارده. "
                f"ملقيناهوش في متجر تاني، فبص على الشحن قبل ما تقرر.")
    if rows:
        cheapest = min(rows, key=lambda r: r["price"])
        label = STORE_LABELS.get(cheapest["store"], cheapest["store"])
        return f"السعر من {label}"
    return (p.get("verdict_reason") or "").strip()


def load_history():
    """price_history.json: {product_id: [{date, lowest}, ...]}. Missing file = no baselines."""
    try:
        with open(os.path.join(HERE, "price_history.json"), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def drop_pct_for(pid, current_low, history):
    """% drop of the current fresh lowest vs the earliest price we recorded for
    this product. No history, no fresh price, or no drop -> 0. Never invented:
    the baseline is a real recorded low from price_history.json.

    2026-12-19: the old rule only accepted a November baseline, and the history
    holds six November points against thousands of December ones, so 844 of 845
    products scored 0 and the «أكبر نزول في السعر» sort came out empty. The
    baseline is now the earliest recorded point whatever its month."""
    # OWNER RULE 2026-12-22: a baseline must come from a store we still track.
    GONE = {"raneen", "sharafdg", "carrefour"}
    entries = sorted((e for e in (history.get(pid) or [])
                      if isinstance(e.get("date"), str)
                      and (e.get("store") or "") not in GONE),
                     key=lambda e: e["date"])
    if not entries or current_low is None:
        return 0
    base = entries[0].get("lowest")
    if not isinstance(base, (int, float)) or base <= 0 or current_low >= base:
        return 0
    return round((base - current_low) / base * 100, 1)

def noon_code(url):
    """Noon product code (Z...Z) from a Noon product URL — the stable key
    that matches a live-search result to its catalog product."""
    if not url:
        return None
    m = re.search(r"/([A-Z0-9]{10,})/p/", url)
    return m.group(1) if m else None

HOME_CATS = ("phones", "laptops", "screens", "big", "home", "kitchen", "tools",
             "fashion-women", "fashion-men", "shoes", "bags", "jewellery", "beauty", "gaming")


def home_lead(payload, per_cat=2, total=24, seed=None):
    """The first cards a visitor sees, spread across the catalogue.

    Owner order 2026-12-21: the homepage must not look like a phone shop. A
    visitor landing from outside should see a phone next to a laptop next to
    clothes next to shoes, so the site reads as a lot of things at a glance.
    Catalogue order put twelve phones on the first screen because phones are the
    biggest category.

    One or two cards per main category, comparison rows first (they are what the
    card design shows off), and the choice is seeded with the date so the grid
    rotates daily instead of showing the same twelve cards every day. Pure
    function of the payload and the seed: a rebuild on the same day is stable.
    """
    import hashlib
    import datetime as _dt
    seed = seed or _dt.date.today().isoformat()

    def h(pid):
        return hashlib.md5((seed + "|" + pid).encode()).hexdigest()

    def has_price(p):
        return any(x.get("price") for x in (p.get("prices") or []))

    picks, seen, pools = [], set(), {}
    for cat in HOME_CATS:
        pool = [p for p in payload if p.get("cat") == cat and has_price(p)]
        cmp_ = sorted([p for p in pool if p.get("compare")], key=lambda p: h(p["id"]))
        rest = sorted([p for p in pool if not p.get("compare")], key=lambda p: h(p["id"]))
        pools[cat] = (cmp_ + rest)[:per_cat]
    # Interleave: one card per category before any category gets its second, so
    # the first row a visitor sees is a phone, a laptop, a screen, a fridge and
    # so on - not two phones in a row. Owner 2026-12-21.
    for round_ in range(per_cat):
        for cat in HOME_CATS:
            row = pools.get(cat) or []
            if round_ < len(row) and row[round_]["id"] not in seen:
                seen.add(row[round_]["id"])
                picks.append(row[round_])
            if len(picks) >= total:
                break
        if len(picks) >= total:
            break
    if len(picks) < total:
        for p in sorted(payload, key=lambda p: h(p["id"])):
            if p["id"] not in seen and has_price(p):
                seen.add(p["id"])
                picks.append(p)
            if len(picks) >= total:
                break
    return picks[:total]


def js_products(products, history):
    out = []
    for p in products:
        prices = []
        for r in p["retailers"]:
            if r.get("store") in NON_PAYING_STORES:
                continue        # see NON_PAYING_STORES: no commission, no row
            if r.get("store") == "amazon":
                # AMAZON POLICY 2026-12-17: row shows with a tracked buy
                # button and AMAZON_PRICE_TEXT, never a price. Only
                # rows carrying our tag render; price is null and infoOnly
                # keeps it out of lowest/verdict/badge/alert math in JS.
                aff = r.get("affiliate_url") or ""
                if SHOW_AMAZON and f"tag={AMAZON_TAG}" in aff and not r.get("broken") and not r.get("unavailable"):
                    prices.append({
                        "store": STORE_LABELS["amazon"], "price": None,
                        "url": None, "buy": aff, "amazon": True, "pays": True,
                        "stale": bool(r.get("stale")),
                        "inStock": bool(r.get("in_stock", True)),
                        "shipIncl": False, "infoOnly": True,
                        "noonCode": None,
                    })
                continue
            # USER ORDER 2026-12-05 16:21: an untracked price is still SHOWN
            # to customers — as display-only info ("للعلم فقط"), never as a
            # buy link and never as the lowest price. The buy path, the
            # "أقل سعر" badge and the verdict stay tracked-only.
            tracked = is_tracked(r)
            prices.append({
                "store": STORE_LABELS.get(r["store"], r["store"]),
                "price": None if r.get("unavailable") else r.get("price"),
                # Noon (owner 2026-12-22): reference price only - no URL
                # for it ships in the page payload at all, so nothing on
                # the page can turn into a noon click.
                "url": None if (r.get("unavailable") or r["store"] in NO_PAY_EGYPT) else r.get("url"),
                "buy": None if r.get("unavailable") else (buy_url(r) if tracked else None),
                "pays": r["store"] not in NO_PAY_EGYPT,
                "stale": bool(r.get("stale")),
                "unavailable": bool(r.get("unavailable")),
                "inStock": bool(r.get("in_stock", True)),
                "shipIncl": bool(r.get("free_shipping_egypt")),
                "note": r.get("note") or "",
                "usd": r.get("price_usd"),
                "fx": r.get("fx_rate"),
                "infoOnly": not tracked,
                "noonCode": noon_code(r.get("affiliate_url") or r.get("url"))
                            if r.get("store") == "noon" else None,
            })
        out.append({
            "id": p["id"], "cat": p["category"], "name": p["name"],
            "spec": p.get("spec", ""), "image": p.get("image"),
            "prices": prices, "verdict": p["verdict"],
            "compare": bool(p.get("compare")),
            "reason": null_verdict_note(p), "drop": bool(p.get("drop")),
            "dropPct": drop_pct_for(p["id"], lowest_fresh(p), history),
            "brand": brand_of(p["name"]),
            "condition": p.get("condition"),
        })
    return out

def js_cats(data):
    counts = {}
    for p in data["products"]:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    cats = [{"id": "all", "label": "الكل"}]
    for c in sorted(data["categories"], key=lambda x: x["sort"]):
        if counts.get(c["id"]):
            cats.append({"id": c["id"], "label": c["label"]})
    return cats, counts

def site_ld():
    """WebSite + Organization for the homepage.

    Google takes the site name it prints above a result from the WebSite
    entity, and ties a brand query to the home page through it. alternateName
    carries both spellings of the name (with and without hamza) plus the
    «موقع» form people search with; logo is the 512px icon of the favicon set
    and sameAs lists only accounts the brand actually runs.
    """
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": SITE + "#website",
                "url": SITE,
                "name": "اشتري إمتى",
                "alternateName": ["اشتري امتى", "موقع اشتري امتى",
                                  "موقع اشتري إمتى", "ishtryemta"],
                "inLanguage": "ar-EG",
                "publisher": {"@id": SITE + "#organization"},
            },
            {
                "@type": "Organization",
                "@id": SITE + "#organization",
                "name": "اشتري إمتى",
                "alternateName": ["اشتري امتى", "ishtryemta"],
                "url": SITE,
                "email": "contact@ishtryemta.com",
                "logo": {
                    "@type": "ImageObject",
                    "url": SITE + "icon-512.png",
                    "width": 512,
                    "height": 512,
                },
                "sameAs": [
                    "https://www.facebook.com/ishtryemta",
                    "https://www.instagram.com/ishtryemta/",
                    "https://www.tiktok.com/@ishtryemta",
                    "https://www.threads.net/@ishtryemta",
                    "https://github.com/Aboyehea/ishtryemta",
                ],
            },
        ],
    }


def json_ld(products):
    """Homepage ItemList. Google read every item here as an invalid merchant
    listing because the Product carried no image (2026-12-19: 776 of 805 items,
    "الحقل image غير مضمَّن"), and its price was a quoted string. A product with
    no image and no brand cannot be a valid listing, so it is left out of the
    list rather than emitted invalid; the page still shows it, this is only the
    structured data."""
    items = []
    pos = 0
    skipped_no_image = 0
    for p in products:
        # The marked-up price must be the number the page shows as its lowest.
        low = shown_lowest(p)
        if low is None:
            continue
        image = p.get("image")
        brand = product_brand(p["name"], p["id"])
        if not image:
            skipped_no_image += 1
            continue
        item = {
            "@type": "Product", "name": ld_name(p["name"]),
            "description": p.get("spec", ""),
            "image": image,
            "sku": sku_of(p["id"]),
            "url": SITE + f"products/{p['id']}.html",
            "offers": {
                "@type": "Offer", "priceCurrency": "EGP",
                "price": (int(low) if float(low).is_integer() else float(low)),
                "itemCondition": ("https://schema.org/RefurbishedCondition"
                                  if p.get("condition") == "refurbished"
                                  else "https://schema.org/NewCondition"),
                "availability": "https://schema.org/InStock",
                "url": SITE + f"products/{p['id']}.html",
            },
        }
        if brand:
            item["brand"] = {"@type": "Brand", "name": brand}
        pos += 1
        items.append({"@type": "ListItem", "position": pos, "item": item})
    json_ld.skipped_no_image = skipped_no_image
    return {"@context": "https://schema.org", "@type": "ItemList",
            "name": "اشتري إمتى — منتجات بأسعار متفحصة في مصر",
            "itemListElement": items}

CATEGORY_DIR = os.path.join(HERE, "category")

# Proper Arabic heading per category, matching what people actually search
# («اسعار الموبايلات في مصر», «اسعار اجهزة المطبخ فى مصر», «اسعار الثلاجات في
# مصر», «اسعار الباور بانك في مصر» — Google autocomplete, hl=ar gl=eg). The
# raw category label («موبايلات») reads wrong after «أسعار», so each category
# gets a heading it can sit in front of. Unknown category -> its own label.
CATEGORY_SEO = {
    "phones": "الموبايلات",
    "big": "الأجهزة الكبيرة",
    "kitchen": "أجهزة المطبخ",
    "heaters": "السخانات",
    "screens": "الشاشات",
    "laptops": "اللابتوبات والكمبيوتر",
    "audio": "السماعات والصوتيات",
    "gaming": "أجهزة الألعاب",
    "fashion-men": "الملابس الرجالي",
    "fashion-women": "الملابس الحريمي",
    "shoes": "الأحذية",
    "bags": "الشنط والإكسسوارات",
    "watches": "الساعات",
    "jewellery": "المجوهرات",
    "beauty": "مستحضرات التجميل والعناية",
    "perfumes": "العطور",
    "home": "مستلزمات البيت والديكور",
    "baby": "مستلزمات الأطفال والمواليد",
    "sports": "مستلزمات الرياضة واللياقة",
    "tools": "العدد والأدوات",
    "car": "إكسسوارات السيارات",
    "power-banks": "الباور بانك",
}

CATEGORY_TEMPLATE = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<script>
/* IN-APP BROWSER FIX (owner 2026-12-22): Facebook, Instagram, Messenger, TikTok and
   Line webviews block target="_blank" popups, so a store link tapped there did
   nothing. In those webviews open store links in the same tab instead. */
(function(){try{var ua=navigator.userAgent||"";if(!/FBAN|FBAV|FB_IAB|Instagram|Messenger|TikTok|Line\//i.test(ua))return;
document.addEventListener("click",function(e){var a=e.target&&e.target.closest?e.target.closest("a[href]"):null;if(!a)return;
var h=a.getAttribute("href")||"";if(!/^https?:/i.test(h))return;
if((a.getAttribute("target")||"")==="_blank"){e.preventDefault();window.location.href=h;}},true);}catch(err){}})();
</script>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="light dark" />
<link rel="icon" href="/favicon.ico" sizes="48x48" />
<link rel="icon" type="image/png" sizes="32x32" href="/icon-32.png" />
<link rel="icon" type="image/png" sizes="96x96" href="/icon-96.png" />
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
<link rel="icon" type="image/svg+xml" href="/icon.svg" />
<link rel="manifest" href="/manifest.json" />
<meta name="theme-color" content="#0a2540" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<meta name="description" content="__DESC__" />
<meta name="robots" content="index, follow" />
<link rel="canonical" href="__CANONICAL__" />
<meta property="og:type" content="website" />
<meta property="og:locale" content="ar_EG" />
<meta property="og:site_name" content="اشتري إمتى" />
<meta property="og:title" content="__TITLE__" />
<meta property="og:description" content="__DESC__" />
<meta property="og:url" content="__CANONICAL__" />
<meta name="twitter:card" content="summary" />
<title>__TITLE__</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap" rel="stylesheet" />
<script type="application/ld+json">
__JSONLD__
</script>
<script type="application/ld+json">
__JSONLD2__
</script>
__GA4__
__ADSENSE__
__CSS__
<style>
.cat-list{list-style:none;padding:0;margin:16px 0;display:grid;gap:8px;max-width:820px}
.cat-list li{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:10px 14px;display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap}
.cat-list .cat-thumb{width:56px;height:56px;flex:none;object-fit:contain;border-radius:8px;background:var(--surface-2)}
.cat-list .cat-thumb.ph{display:block}
.cat-list .cat-main{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;gap:4px}
.cat-list .cat-main a{font-weight:700;text-decoration:none}
.cat-list a{font-weight:700;text-decoration:none}
.cat-list a:hover{text-decoration:underline}
.cat-list .p{color:var(--muted);font-size:.92rem;white-space:nowrap}
.cat-list .p b{color:var(--ink);font-weight:800}
.cat-intro{max-width:720px}
.catnav a{margin-inline-end:12px;white-space:nowrap;font-weight:700}
</style>
</head>
<body>
<header class="topbar">
  <div class="wrap topbar-in">
    <a class="brand" href="../index.html">
      <span class="brand-mark">٪</span>
      <span class="brand-name">اشتري إمتى<small>دليلك لأسعار مصر — قارن قبل ما تدفع</small></span>
    </a>
    <a class="app-btn" href="../Ishtryemta_App_v11.apk" download>نزّل التطبيق</a>
    <div class="bell-wrap">
      <button class="bell-top" id="bellBtn" title="تنبيهات الأسعار" aria-label="تنبيهات الأسعار"><svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg><span class="bell-count hide" id="bellCount">0</span></button>
      <div class="alerts-panel" id="alertsPanel">
        <h3>تنبيهات الأسعار بتاعتك</h3>
        <p>هننبهك هنا لما سعر منتج من اللي بتتابعهم ينزل. التنبيهات بتتحفظ على جهازك.</p>
        <div class="watch-row"><button class="watch-btn" id="pageWatch" type="button" aria-pressed="false"><svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg><span>نبّهني لو سعره نزل</span></button></div>
        <button class="push-btn" id="pushBtn" type="button">فعّل الإشعارات</button>
        <p class="push-msg" id="pushMsg"></p>
        <div id="alertsList"></div>
      </div>
    </div>
  </div>
</header>
<div id="ref-chip" class="refchip" hidden>وصلت من عند <span id="ref-name"></span> — الأسعار هنا بتوفّر لك فلوس</div>
<main class="wrap prod-page">
  <p class="crumb"><a href="../index.html">الرئيسية</a> / __LABEL__</p>
  <h1>أسعار __LABEL__ في مصر</h1>
  <p class="cat-intro">__INTRO__</p>
  <ul class="cat-list">__ITEMS__</ul>
  __AD_CAT__
  <p class="catnav"><b>تصنيفات تانية:</b> __OTHERS__</p>
  __SEO_HUB__
  <p><a href="../index.html">← رجوع للمتجر</a></p>
</main>
<footer>
  <div class="wrap">
    <p><b>اشتري إمتى</b> — دليل أسعار مستقل. روابط تسوق: قد نربح عمولة بدون زيادة عليك.</p>
    __AMAZON_NOTE__
    <p><a href="../guides/">أدلة الشراء</a> · <a href="../editorial-policy.html">السياسة التحريرية</a> · <a href="../about.html">من نحن</a> · <a href="../contact.html">اتصل بنا</a> · <a href="../privacy.html">سياسة الخصوصية</a> · <a href="../terms.html">الشروط والأحكام</a></p>
  </div>
</footer>
__HEADER_JS__
__AD_PUSH__
<script src="../pwa-prompt.js" defer></script>
<script src="../ref-partner.js" defer></script>
</body>
</html>
"""

CSS = """<style>
:root{
  --bg:#f4f6f9; --surface:#ffffff; --surface-2:#e9edf3; --ink:#0a2540; --muted:#54687c;
  --line:#d7dee8; --navy:#0a2540; --navy-strong:#071c31; --gold:#e8a90c; --gold-strong:#a8740a;
  --gold-soft:#fdf3d7; --green:#0d7a4a; --green-soft:#e0f1e6; --amber:#a86f06; --amber-soft:#fbf0d3;
  --hero-bg:#0a2540; --hero-ink:#ffffff; --hero-muted:#b9c7d8; --shadow:0 10px 30px rgba(10,37,64,.10);
  color-scheme:light;
}
@media (prefers-color-scheme: dark){
  :root{
    --bg:#081826; --surface:#0e2a44; --surface-2:#14334f; --ink:#eef3f8; --muted:#9db2c6;
    --line:#1f425f; --navy:#0a2540; --navy-strong:#06182c; --gold:#e8a90c; --gold-strong:#f0bc2e;
    --gold-soft:#3a2f08; --green:#3ecf8e; --green-soft:#143527; --amber:#e5b34a; --amber-soft:#38300f;
    --hero-bg:#06182c; --hero-ink:#ffffff; --hero-muted:#93a9bf; --shadow:0 10px 30px rgba(0,0,0,.35);
    color-scheme:dark;
  }
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"IBM Plex Sans Arabic",system-ui,sans-serif;line-height:1.7;-webkit-font-smoothing:antialiased}
button,input{font:inherit}
a{color:var(--gold-strong)}
.wrap{max-width:1160px;margin:0 auto;padding:0 20px}
.topbar{position:sticky;top:0;z-index:40;background:var(--bg);border-bottom:1px solid var(--line);box-shadow:0 2px 16px rgba(10,37,64,.06)}
.topbar-in{display:flex;align-items:center;gap:14px;padding:10px 0}
/* partner chip — shown on any page when a ?ref= partner is active */
.refchip{background:#0a2540;color:#fff;border-bottom:3px solid #e8a90c;text-align:center;padding:10px 16px;font-weight:700;font-size:.95rem}
.refchip #ref-name{color:#e8a90c}
.refchip[hidden]{display:none}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--ink)}
.brand-mark{width:42px;height:42px;border-radius:12px;flex:none;background:var(--navy);color:var(--gold);display:grid;place-items:center;font-family:"Cairo",sans-serif;font-weight:900;font-size:1.4rem}
.brand-name{font-family:"Cairo",sans-serif;font-weight:800;font-size:1.3rem;line-height:1.15}
.brand-name small{display:block;font-family:"IBM Plex Sans Arabic",sans-serif;font-weight:500;font-size:.72rem;color:var(--muted)}
.bell-wrap{position:relative;margin-inline-start:auto}
.bell-top{position:relative;width:42px;height:42px;border-radius:12px;padding:0;border:1.5px solid var(--line);background:var(--surface);color:var(--ink);display:grid;place-items:center;cursor:pointer;font-size:1.15rem}
.bell-top svg{width:20px;height:20px}
.bell-top:hover{border-color:var(--gold);color:var(--gold-strong)}
.app-btn{margin-inline-start:auto;display:inline-flex;align-items:center;gap:6px;background:var(--gold);color:#1a1206;font-weight:800;font-size:.9rem;padding:9px 14px;border-radius:12px;text-decoration:none;white-space:nowrap}
.app-btn:hover{filter:brightness(1.07)}
.bell-count{position:absolute;top:-6px;inset-inline-end:-6px;min-width:20px;height:20px;padding:0 5px;border-radius:999px;background:var(--gold);color:var(--navy);font-size:.72rem;font-weight:800;line-height:20px;text-align:center;border:2px solid var(--bg)}
.bell-count.hide{display:none}
.alerts-panel{position:absolute;top:calc(100% + 10px);inset-inline-end:0;width:340px;max-width:calc(100vw - 32px);z-index:50;background:var(--surface);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow);padding:14px;display:none}
.alerts-panel.open{display:block}
.alerts-panel h3{margin:0 0 6px;font-family:"Cairo",sans-serif;font-size:1rem}
.alerts-panel p{margin:0 0 8px;color:var(--muted);font-size:.85rem}
.push-btn{width:100%;border:0;border-radius:12px;background:var(--gold);color:var(--navy);font-weight:800;padding:10px 14px;cursor:pointer;margin:2px 0 6px}
.push-btn:disabled{background:var(--green-soft);color:var(--green);cursor:default}
.push-msg{font-size:.82rem;color:var(--muted)}
.alert-item{display:flex;justify-content:space-between;gap:8px;padding:8px 0;border-top:1px solid var(--line);font-size:.9rem}
.alert-item b{font-weight:700}
.alert-item .rm{background:none;border:0;color:var(--muted);cursor:pointer;font-size:1rem;line-height:1}
.alert-item a{color:inherit;text-decoration:none;font-weight:700}
.alert-item a:hover{text-decoration:underline}
.watch-row{margin:0 0 8px}
.watch-row .watch-btn{width:100%;height:auto;padding:9px 12px;border-radius:12px;display:flex;align-items:center;justify-content:center;gap:8px;font:inherit;font-size:.9rem;font-weight:800}
.hero{background:var(--hero-bg);color:var(--hero-ink);padding:30px 0 26px}
.hero h1{font-family:"Cairo",sans-serif;font-weight:900;font-size:2rem;line-height:1.25;margin:0 0 6px}
.hero h1 .gold{color:var(--gold)}
.hero p.tagline{font-size:1.05rem;font-weight:700;color:var(--gold);margin:0 0 16px}
.search-box{display:flex;gap:8px;max-width:640px}
.search-box input{flex:1;border-radius:12px;border:1.5px solid transparent;padding:10px 14px;background:var(--surface);color:var(--ink);min-height:2.75rem}
.search-box input:focus{outline:2px solid var(--gold)}
.search-box button{border:0;border-radius:12px;background:var(--gold);color:var(--navy);font-weight:800;padding:10px 20px;cursor:pointer;min-height:2.75rem}
.search-box button:hover{background:#cf9207}
.search-box button.searched{background:#c98f05;box-shadow:0 2px 12px rgba(232,169,12,.55)}
.filters{padding:14px 0 4px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
/* Category strip (Noon/Jumia style): ONE horizontal scrollable row — no wrapping, no counts. */
.cat-strip{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;scroll-snap-type:x proximity;padding:14px 0 10px;-webkit-overflow-scrolling:touch;mask-image:linear-gradient(to left,#000 92%,transparent)}
.cat-strip::-webkit-scrollbar{display:none}
.cat-strip .chip{flex:0 0 auto;scroll-snap-align:start;white-space:nowrap}
.toolbar{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;padding:2px 0 10px}
.toolbar .filters{padding:0}
.chip{border:1.5px solid var(--line);background:var(--surface);color:var(--ink);border-radius:999px;padding:7px 16px;cursor:pointer;font-weight:700;font-size:.92rem}
.chip:hover{border-color:var(--gold)}
/* Active selection: unmistakable in light AND dark mode — strong gold fill, dark navy text, ✓ prefix, shadow. Explicit hex colors so both themes render identically. */
.chip.active,.chip.active.gold{background:#e8a90c;border-color:#c98f05;color:#0a2540;font-weight:800;box-shadow:0 2px 12px rgba(232,169,12,.45)}
.chip.active::before{content:"✓ "}
.filters .sep{flex-basis:100%;height:0}
.filters-label{font-weight:700;font-size:.9rem;color:var(--muted);margin-inline-end:2px}
.results-count{margin:10px 0 0;color:var(--muted);font-size:.9rem}
/* Sort control: a native dropdown, visually distinct from the filter chips — always gold-filled, navy bold text, so it reads as a sort control, not a filter. Explicit colors = identical in light and dark mode. */
.sort-row{align-items:center}
.sort-label{font-size:1rem;color:var(--ink)}
#sortSelect{background:#e8a90c;color:#0a2540;border:2px solid #c98f05;border-radius:12px;padding:8px 12px;font-weight:800;cursor:pointer;box-shadow:0 2px 10px rgba(232,169,12,.35);max-width:100%}
#sortSelect:focus{outline:2px solid var(--gold-strong);outline-offset:1px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px;padding:12px 0 28px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow);padding:14px;display:flex;flex-direction:column;gap:10px;overflow:hidden}
.card-img{width:100%;height:170px;object-fit:contain;background:var(--surface-2);border-radius:12px}
.card-top{display:flex;justify-content:space-between;align-items:center;gap:8px}
.cat{font-size:.72rem;font-weight:700;color:var(--muted);background:var(--surface-2);border-radius:999px;padding:3px 10px}
.watch-btn{border:1.5px solid var(--line);background:var(--surface);border-radius:10px;width:34px;height:34px;cursor:pointer;flex:none;display:grid;place-items:center;color:var(--muted);padding:0}
.watch-btn svg{width:19px;height:19px}
.watch-btn.on{border-color:var(--gold);background:var(--gold-soft);color:var(--gold-strong)}
.card h2{font-family:"Cairo",sans-serif;font-size:1.05rem;line-height:1.45;margin:0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.card-name{color:var(--ink);text-decoration:none}
.card-name:hover{color:var(--gold-strong)}
.price-line{display:flex;align-items:baseline;gap:6px;margin-top:auto}
.price-line b{font-family:"Cairo",sans-serif;font-size:1.35rem;font-weight:800;line-height:1.2}
.price-line b small{font-size:.8rem;font-weight:700;color:var(--muted)}
.price-line .store{color:var(--muted);font-size:.88rem;font-weight:600}
.card-actions{display:flex;gap:8px;align-items:center}
.buy-btn.big{flex:1;text-align:center;font-size:.92rem;border-radius:12px;padding:9px 12px}
.verdict-badge{flex:none;font-size:.75rem;font-weight:800;border-radius:999px;padding:5px 10px;white-space:nowrap}
.verdict-badge.buy{background:var(--green-soft);color:var(--green)}
.verdict-badge.wait{background:var(--amber-soft);color:var(--amber)}
.verdict-badge.none{background:var(--surface-2);color:var(--muted)}
.prices{display:flex;flex-direction:column;gap:6px;border-top:1px dashed var(--line);padding-top:10px}
.save-line{font-size:.8rem;color:var(--green);font-weight:700;margin-top:6px}
.same-line{font-size:.78rem;color:var(--muted);font-weight:600;margin-top:6px}
.price-row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:.95rem;flex-wrap:wrap}
.price-row .store{font-weight:600;min-width:0}
.price-row .store a{color:inherit;text-decoration:none;border-bottom:1px dotted var(--gold-strong)}
.price-row .store a:hover{color:var(--gold-strong)}
.price-row .val{font-weight:800;white-space:nowrap}
.price-row .val small{font-weight:500;color:var(--muted);font-size:.78rem}
.ship-warn{margin:-2px 0 6px;font-size:.72rem}
.ship-warn summary{display:inline-block;cursor:pointer;list-style:none;color:#8a5a00;background:#fff4d6;border:1px solid #f0d79a;border-radius:999px;padding:1px 8px;line-height:1.6;font-weight:600}
.ship-warn summary::-webkit-details-marker{display:none}
.ship-warn[open] summary{background:#ffe9b8}
.ship-warn-body{color:var(--muted);margin-top:3px;line-height:1.5}
.badge-lowest{background:var(--gold);color:var(--navy);font-size:.7rem;font-weight:800;border-radius:999px;padding:2px 8px;margin-inline-start:6px;white-space:nowrap}
.tag-stale{font-size:.72rem;color:var(--muted);font-weight:600}
.tag-info{font-size:.72rem;color:var(--gold-strong);font-weight:700}
.tag-ship{font-size:.72rem;color:var(--green);font-weight:700;white-space:nowrap}
.buy-btn{display:inline-block;background:var(--gold);color:var(--navy);font-size:.78rem;font-weight:800;border-radius:999px;padding:3px 12px;margin-inline-start:6px;text-decoration:none;white-space:nowrap}
.buy-btn:hover{filter:brightness(1.07)}
/* The Amazon row carries a sentence, not a word (owner order 2026-12-19:
   «الزرار كان بيتقطع على الموبايل»). Its value cell may shrink and its label
   wraps, so the whole sentence stays inside the card at 360px and 390px
   without changing any other row's look. */
.price-row.amz-row .val{white-space:normal;min-width:0;text-align:end}
.price-row.amz-row .buy-btn.amz{max-width:100%;white-space:normal;text-align:center;line-height:1.4;margin-inline-start:0;border-radius:12px;padding:5px 10px}
.verdict{border-radius:12px;padding:10px 12px;font-size:.95rem}
.verdict.buy{background:var(--green-soft);color:var(--green)}
.verdict.wait{background:var(--amber-soft);color:var(--amber)}
.verdict.note{background:var(--surface-2);color:var(--muted)}
.verdict b{font-family:"Cairo",sans-serif}
.verdict .why{display:block;font-size:.88rem;font-weight:500;margin-top:2px}
.checked{font-size:.78rem;color:var(--muted);margin-top:auto}
.empty{grid-column:1/-1;text-align:center;color:var(--muted);padding:40px 0}
/* Live Noon results (Worker) — automatic, shown only when the catalog has zero hits. */
.live-title{font-family:"Cairo",sans-serif;font-size:1.25rem;margin:6px 0 4px}
.live-loading{grid-column:1/-1;text-align:center;color:var(--muted);padding:34px 0;font-weight:700}
.live-spinner{display:inline-block;width:22px;height:22px;border:3px solid var(--line);border-top-color:var(--gold);border-radius:50%;vertical-align:-6px;margin-inline-end:8px;animation:live-spin .8s linear infinite}
@keyframes live-spin{to{transform:rotate(360deg)}}
.crumb{font-size:.88rem;color:var(--muted);margin:0 0 6px}
.crumb a{color:var(--gold-strong);text-decoration:none}
.related{margin:0 0 30px}
.related h2{font-family:"Cairo",sans-serif;font-size:1.25rem;margin:0 0 10px}
.related ul{margin:0;padding:0;list-style:none;display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px}
.related li{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.related li a{text-decoration:none;color:var(--ink);font-weight:700}
.related li a:hover{color:var(--gold-strong)}
.related li span{display:block;color:var(--muted);font-size:.85rem}
/* «قارن قبل ما تدفع» (2026-12-20): the comparison a shopper is actually making,
   side by side, with one link out to the nearest alternative product. */
.vs{margin:26px 0 4px;max-width:760px;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:16px 18px}
.vs h2{font-family:"Cairo",sans-serif;font-size:1.15rem;margin:0 0 12px}
.vs-grid{display:grid;grid-template-columns:1fr auto 1fr;gap:10px;align-items:stretch}
.vs-card{display:flex;flex-direction:column;gap:6px;border:1px solid var(--line);border-radius:12px;padding:12px;text-decoration:none;color:var(--ink);background:var(--surface-2)}
.vs-card:hover{border-color:var(--gold)}
.vs-card .vs-tag{font-size:.72rem;font-weight:800;color:var(--muted)}
.vs-card b{font-size:.98rem;line-height:1.4}
.vs-card .vs-price{font-weight:800}
.vs-card .verdict-badge{align-self:flex-start;margin-top:2px}
.vs-mid{align-self:center;font-weight:800;color:var(--muted);font-size:.85rem}
.vs-note{margin:12px 0 0;font-size:.9rem;color:var(--muted)}
@media(max-width:560px){.vs-grid{grid-template-columns:1fr}.vs-mid{justify-self:center}}
/* Ad units (2026-12-20): a slot renders nothing until AdSense fills it, so a
   page never shows a hole while the account is still under review. */
.ad-wrap{margin:0;max-width:100%;overflow:hidden}
.ad-wrap ins{display:block;width:100%;max-width:100%}
.ad-wrap ins[data-ad-status="filled"]{margin:24px 0}
.ad-wrap:has(ins[data-ad-status="unfilled"]){display:none}
.ad-preview{display:block!important;height:auto!important;border:2px dashed var(--gold);border-radius:12px;padding:10px;margin:24px 0}
.ad-preview ins{min-height:250px}
.ad-preview .ad-ph{margin:0;font-size:.8rem;font-weight:700;color:var(--gold-strong);text-align:center}
/* In-grid ad card: spans the grid so it reads as a break in the list, not as
   one more product. */
.grid .ad-wrap{grid-column:1/-1}
.prod-page{padding-top:22px;padding-bottom:10px}  /* was `padding:22px 0 10px`, which wiped .wrap's 20px side padding and pushed the price rows (and the Amazon button) flush to the screen edge on phones */
.prod-page h1{font-family:"Cairo",sans-serif;font-size:1.6rem;line-height:1.4;margin:0 0 6px}
/* Long Arabic headings were getting cut off at both ends on phone width on
   the category pages: the rule lived only in the product template. */
.prod-page h1,.prod-page .crumb,.prod-page .ask,.cat-intro,.legal h1{overflow-wrap:anywhere;word-break:break-word;max-width:100%}
.prod-page .fullname{color:var(--muted);font-size:.95rem;margin:0 0 8px}
.how{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:18px 20px;margin-bottom:28px}
.how h2{font-family:"Cairo",sans-serif;margin:0 0 12px;font-size:1.25rem}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
.step b{display:block;font-family:"Cairo",sans-serif;margin-bottom:2px}
.step b span{color:var(--gold-strong)}
.step p{margin:0;color:var(--muted);font-size:.92rem}
footer{background:var(--navy-strong);color:#c8d6e5;padding:18px 0 22px;font-size:.88rem}
footer b{color:#fff;font-family:"Cairo",sans-serif}
footer p{margin:0}
@media (max-width:640px){.hero h1{font-size:1.6rem}.search-box{flex-direction:column}.search-box button{width:100%}.grid{grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px}.card{padding:10px}.card-img{height:140px}.price-line b{font-size:1.15rem}.card-actions{flex-direction:column;align-items:stretch}.verdict-badge{text-align:center}.app-btn{font-size:.8rem;padding:8px 10px}.brand-name small{display:none}}
</style>"""

JS = """<script>
/* مولّد آليًا من products.json بواسطة build.py — لا تعدل الأسعار هنا، عدّل products.json ثم شغّل build.py.
   stale:true = آخر سعر مسجل للمتجر (زحف قديم) وليس سعرًا حيًا مؤكدًا اليوم. */
/* The catalogue does NOT live in this document (2026-12-19): it is fetched
   from products/catalogue.js after the page is up. Inlining all 845 products made index.html
   1.7 MB, so a phone had to download and parse the whole catalogue before it
   could paint anything. Everything below runs unchanged once the data lands. */
let PRODUCTS = [];
let booted = false;
const CATS = __CATS_JSON__;
/* First screen (2026-12-19): the first 12 products are inline so the first
   cards paint before products/catalogue.js arrives; the full catalogue then
   takes over from card 13 without re-drawing what is already on screen. */
const FIRST_PRODUCTS = __FIRST_JSON__;
let totalCount = __TOTAL__;
let fullLoaded = false;
let interacted = false;
const VERDICTS = [
  {id:"all", label:"كل الأحكام"},
  {id:"buy", label:"اشتري دلوقتي"},
  {id:"wait", label:"استنى"}
];
/* Sort is a SORT, not a filter: it only reorders, never hides products. */
let sortMode = "default"; // default | drop | low | high
const SORT_LABELS = {default:"الافتراضي", drop:"أكبر نزول في السعر", low:"أقل سعر أولاً", high:"أعلى سعر أولاً"};

/* Live search (Cloudflare Worker ishtryemta-live): called only when the local
   catalog has zero hits — Noon only, automatic, no external search button. */
const WORKER_URL = "https://ishtryemta-live.ishtryemta.workers.dev";
/* Noon (owner 2026-12-22): reference price only. Its Egypt orders pay no
   commission, so no noon link, button or UTM ships in this page - a live
   noon result renders as a price to compare against, never an exit. */

const fmt = n => Math.round(n).toLocaleString("en-US");
/* TITLES CLAMP AT A WORD BOUNDARY (2026-12-21). The card headline used to be
   cut by CSS mid-word («...جيجا رام 256 + جيجا...»), which reads as broken
   text. The full name is always on the product page the card links to; the
   card only ever shows a whole-word prefix. */
const clampName = (s, n) => {
  s = String(s || "");
  if (s.length <= n) return s;
  let cut = s.slice(0, n);
  const sp = cut.lastIndexOf(" ");
  if (sp > n * 0.6) cut = cut.slice(0, sp);
  return cut.replace(/[\s—\-،,]+$/, "") + "…";
};
/* Bell icon (inline SVG — no emoji as UI icons). */
const BELL_SVG = '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg>';
/* Share icon (inline SVG — no emoji as UI icons). The button itself lives in
   render(); the click logic lives in share.js (loaded with defer). */
const SHARE_SVG = '<svg viewBox="0 0 24 24" width="19" height="19" fill="currentColor" aria-hidden="true"><path d="M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92 1.61 0 2.92-1.31 2.92-2.92S19.61 16.08 18 16.08z"/></svg>';
/* Lowest price the customer can actually BUY at — tracked rows only.
   An info-only ("للعلم فقط") price is display-only and never counts here. */
const lowestFresh = p => Math.min(...p.prices.filter(x => !x.stale && !x.unavailable && x.inStock !== false && !x.infoOnly).map(x => x.price));

/* Noon product code (Z...Z) from a live result's buyUrl — matches the
   catalog product whose Noon URL carries the same code. */
function noonCode(url){ const m = String(url || "").match(new RegExp("/([A-Z0-9]{10,})/p/")); return m ? m[1] : null; }
/* Jumia product-URL tail (mpg... or trailing digits) from a live result's
   URL — matches the catalog product whose Jumia row URL carries the same
   tail. Exact tail equality (not substring) so similar ids never collide. */
function jumiaTail(url){
  const m = String(url || "").match(/\/([^\/\?#]+)\.html(?:[\?#]|$)/);
  if (!m) return null;
  const mm = m[1].match(/(mpg\d+|\d{6,})$/);
  return mm ? mm[1] : null;
}
function catalogMatchFor(liveUrl){
  const code = noonCode(liveUrl);
  if (code) return PRODUCTS.find(p => p.prices.some(r => r.noonCode === code)) || null;
  const tail = jumiaTail(liveUrl);
  if (tail) return PRODUCTS.find(p => p.prices.some(r => r.url && jumiaTail(r.url) === tail)) || null;
  return null;
}
/* Comparison rows for a catalog product, minus the row of the store the live
   card already shows (default "نون"): tracked rows link to the store,
   info-only rows show the price as plain text with a "للعلم فقط" tag — no link. */
function condBadge(p){ return p.condition === "refurbished" ? '<span class="badge-lowest">مجدد</span>' : ""; }
function cmpRowsHtml(p, excludeStore){
  const ex = excludeStore || "نون";
  const fresh = p.prices.filter(x => !x.stale && !x.unavailable && x.inStock !== false && x.store !== ex);
  const shownAll = fresh.filter(x => !x.amazon);
  const shownLow = shownAll.length ? Math.min(...shownAll.map(x => x.price)) : null;
  const tracked = fresh.filter(x => !x.infoOnly).sort((a, b) => a.price - b.price);
  const info = fresh.filter(x => x.infoOnly && !x.amazon).sort((a, b) => a.price - b.price);
  const trackedHtml = tracked.map((r, i) => {
    const storeHtml = (r.buy && r.pays !== false)
      ? '<a href="' + esc(r.buy) + '" target="_blank" rel="noopener noreferrer nofollow sponsored">' + esc(r.store) + '</a>'
      : esc(r.store);
    const lowBadge = (shownLow !== null && r.price === shownLow) ? '<span class="badge-lowest">أقل سعر معروض</span>' : "";
    const shipTag = r.shipIncl ? ' <span class="tag-ship">شامل الشحن لمصر</span>' : "";
    const warn = r.note ? '<details class="ship-warn"><summary>الشحن غالي</summary><div class="ship-warn-body">' + esc(r.note) + (r.usd ? ' • السعر محوّل من ' + esc(String(+r.usd)) + '$ بسعر ' + esc(r.fx ? String((+r.fx).toFixed(2)) : '') : '') + '</div></details>' : "";
    return '<div class="price-row"><span class="store">' + storeHtml + lowBadge + shipTag + '</span><span class="val">' + fmt(r.price) + ' <small>جنيه</small>' + condBadge(p) + '</span></div>' + warn;
  }).join("");
  /* OWNER RULE 2026-12-21: an untracked price is information, not an exit. The
     store name is plain text - no href, no target, nothing to click. */
  const infoHtml = info.filter(r => !r.amazon).map(r =>
    '<div class="price-row"><span class="store">' + esc(r.store) + ((shownLow !== null && r.price === shownLow) ? '<span class="badge-lowest">أقل سعر معروض</span>' : "") + '</span><span class="val">' + fmt(r.price) + ' <small>جنيه</small></span></div>'
  ).join("");
  /* Amazon (policy 2026-12-19): tracked button, «شوف السعر على أمازون», no
     price, never in lowest/badge/verdict. Shown even when its stored price
     is stale, because no price is displayed at all. */
  const amzHtml = (ex === "أمازون") ? "" : p.prices.filter(x => x.amazon && x.buy && !x.unavailable).map(r =>
    '<div class="price-row amz-row"><span class="store">' + esc(r.store) + (r.inStock === false ? ' <span class="tag-stale">(غير متوفر)</span>' : "") + '</span><span class="val"><a class="buy-btn amz" href="' + esc(r.buy) + '" target="_blank" rel="noopener noreferrer nofollow sponsored">شوف السعر على أمازون</a></span></div>'
  ).join("");
  return trackedHtml + infoHtml + amzHtml;
}

/* Arabic-normalized search: أ/إ/آ/ٱ→ا، ة→ه، ى→ي، ٠-٩→0-9، strip diacritics + tatweel, collapse spaces. */
function normAr(s){
  return String(s).toLowerCase().replace(/[أإآٱ]/g,"ا").replace(/ة/g,"ه").replace(/ى/g,"ي").replace(/[٠-٩]/g, d => "٠١٢٣٤٥٦٧٨٩".indexOf(d))
    .replace(/[\\u064B-\\u0655\\u0640]/g,"").replace(/\\s+/g," ").trim();
}
function searchHay(p){
  const catLabel = (CATS.find(c => c.id === p.cat) || {label:""}).label;
  return normAr([p.name, p.spec, catLabel, p.brand || "", p.id.replace(/-/g, " "), p.prices.map(x => x.store).join(" ")].join(" "));
}
/* Split tokens at letter↔digit boundaries (UA43F6000 → ua, 43, f6000) and add
   light-stem variants (شاشات/شاشه → شاش) so size + category words match model
   codes and plurals. Query words get the same treatment in render(). The stem
   keeps the original word when it would get shorter than 3 chars, so "وات"
   never degrades to "و" and still can't match "سنوات". */
function splitNum(t){ return t.replace(/([a-zا-ي])(\d)/g, "$1 $2").replace(/(\d)([a-zا-ي])/g, "$1 $2").split(" "); }
function stem(w){ const s = w.replace(/ات$/, "").replace(/ه$/, ""); return s.length >= 3 ? s : w; }
/* Search scoring (2026-12-19). The old rule was "every query word is a prefix
   of some token", so «آيفون 15» returned a 15W MagSafe case: the accessory's
   title carries both words and the phones did not outrank it. Now the product
   NAME weighs more than the spec/id tokens, an exact number in the name beats
   a number glued into a model code (15 vs 15W), a contiguous phrase match gets
   a bonus, and accessory words are pushed down unless the shopper asked for an
   accessory. */
const ACC_WORDS = ["كفر","جراب","غطاء","حمايه","حماية","سكرين","فيلم","كابل","محول","ادابتر","حامل","ستاند","لاصق","قلم","ريموت","حافظة","شاحن","شنطة"];
/* ALIAS GROUPS (2026-12-19): how a shopper types a brand or a category versus
   how the catalogue spells it — «ايفون»/«iphone», «تلفزيون»/«شاشة»,
   «تلاجة»/«ثلاجة», «لاب توب»/«لابتوب». search-aliases.json is the single
   source; build.py inlines it here and sync_search_aliases.py copies the same
   JSON into the worker, so the catalogue search and the live search agree. */
const SEARCH_GROUPS = __SEARCH_GROUPS__;
const GROUP_FORMS = {}, GROUP_TOKENS = {}, ALIAS_PHRASES = [];
SEARCH_GROUPS.forEach(g => {
  const forms = (g.forms || []).map(normAr).filter(Boolean);
  GROUP_FORMS[g.id] = forms;
  forms.forEach(f => [f, f.replace(/\s+/g, "")].forEach(f0 => [f0, stem(f0)].forEach(t => {
    if (!GROUP_TOKENS[t]) GROUP_TOKENS[t] = [];
    if (GROUP_TOKENS[t].indexOf(g.id) < 0) GROUP_TOKENS[t].push(g.id);
  })));
  forms.forEach(f => { if (f.indexOf(" ") > 0) ALIAS_PHRASES.push([f, f.replace(/\s+/g, "")]); });
});
/* «لاب توب» answers as «لابتوب»: a form written with a space also matches as
   one word, which is how the catalogue spells most of these. */
function normQuery(s){
  let t = normAr(s);
  for (const ph of ALIAS_PHRASES) t = t.split(ph[0]).join(ph[1]);
  return t;
}
/* Which alias groups a product belongs to. cat limits a group to one
   category; name demands one of its words in the product NAME, so a vacuum
   in the شاشات category never joins the TV group. */
function productGroups(p){
  const toks = normAr([p.name, p.spec || "", p.id.replace(/-/g, " ")].join(" "))
    .split(/[^a-z0-9\u0600-\u06FF]+/).filter(Boolean);
  const set = {};
  toks.forEach(t => { set[t] = 1; });
  const hay = " " + toks.join(" ") + " ";
  const nm = " " + normAr(p.name) + " ";
  const out = [];
  for (const g of SEARCH_GROUPS) {
    if (g.cat && p.cat !== g.cat) continue;
    if (g.name && !g.name.some(h => nm.indexOf(normAr(h)) >= 0)) continue;
    /* catOnly groups (موبايل، لابتوب) name a category that holds nothing else,
       so every product in it belongs: the shopper typed the category, not a
       word the catalogue happens to print. Broad categories such as «big»
       (fridges, cookers, washing machines) are matched by word instead, or
       «تكييف» would answer with a fridge. */
    if (g.catOnly) { out.push(g.id); continue; }
    const hit = GROUP_FORMS[g.id].some(f => f.indexOf(" ") > 0 ? hay.indexOf(" " + f + " ") >= 0 : !!set[f]);
    if (hit) out.push(g.id);
  }
  return out;
}
/* One query word against one product: a name match beats a spec, id or store
   match, and an alias group answers for every form it lists. */
function wordHit(p, w){
  let hit = 0;
  /* Prefix matching only for words of 3+ letters: at 1-2 letters it turns
     model codes into brands («hp» used to answer with a 1200W car vacuum
     whose code is HPW1200, and «ac» with headphones whose id says "active"). */
  const pre = w.length > 2;
  if (p._nameToks.some(t => t === w)) hit = 6;
  else if (pre && p._nameToks.some(t => t.startsWith(w))) hit = 4;
  else if (p._tokens.some(t => t === w)) hit = 2;
  else if (pre && p._tokens.some(t => t.startsWith(w))) hit = 1;
  const gids = GROUP_TOKENS[w];
  if (gids && p._groups) {
    const g = gids.find(id => p._groups.indexOf(id) >= 0);
    if (g) {
      /* A product that belongs to the alias group is what the shopper asked
         for, so it outranks a single-word coincidence in another name (the
         LED strip whose name ends in «تلفزيون» is not a television). 15 is the
         most a plain name match can reach: 6 + 3 (every word in the name) +
         5 (the whole query as one phrase). */
      const inName = GROUP_FORMS[g].some(f => p._nameNorm.indexOf(f) >= 0);
      hit = Math.max(hit, inName ? 15 : 4);
      /* Brand-first naming («هواوي نوفا 16s» vs «سماعات هواوي») wins a tie. */
      if (inName && GROUP_FORMS[g].some(f => p._nameNorm.indexOf(f) === 0)) hit += 1;
    }
  }
  return hit;
}
/* Build the whole search index once - called by boot() when the
   catalogue arrives (it is fetched after the page is up). */
function indexCatalog(){
PRODUCTS.forEach(p => { p._hay = searchHay(p); p._tokens = p._hay.split(/[\\s\\-–—\\/().,،:؛]+/).filter(Boolean); });

PRODUCTS.forEach(p => { const sp = p._tokens.flatMap(t => splitNum(t)); p._tokens = sp.concat(sp.map(stem)).filter(Boolean); });
PRODUCTS.forEach(p => {
  p._nameNorm = normAr(p.name);
  p._rawToks = p._nameNorm.split(/[\s\-–—\/().,،:؛]+/).filter(Boolean);
  const nsp = p._rawToks.flatMap(t => splitNum(t));
  p._nameToks = nsp.concat(nsp.map(stem)).filter(Boolean);
});
/* Alias groups per product, plus the one-word form of any multi-word form
   («باور بانك» → «باوربانك») so a joined query still hits these products. */
PRODUCTS.forEach(p => {
  p._groups = productGroups(p);
  const extra = [];
  p._groups.forEach(gid => GROUP_FORMS[gid].forEach(f => { if (f.indexOf(" ") > 0) extra.push(f.replace(/\s+/g, "")); }));
  if (extra.length) p._tokens = p._tokens.concat(extra);
});
}
let activeCat = "all", activeVerdict = "all", query = "";
const ALERT_KEY = "ishtryemta_alerts_v1";
const getAlerts = () => { try { return JSON.parse(localStorage.getItem(ALERT_KEY) || "[]"); } catch(e){ return []; } };
const saveAlerts = a => localStorage.setItem(ALERT_KEY, JSON.stringify(a));

/* Web Push — price alerts even when the site is closed. The VAPID public key
   is public by design; the subscription + followed/viewed ids are POSTed to
   the Worker (/subscribe), which sends the push when a followed price drops. */
const VAPID_PUBLIC_KEY = "__VAPID_PUBLIC_KEY__";
const VIEWED_KEY = "ishtryemta_viewed_v1";
const getViewed = () => { try { return JSON.parse(localStorage.getItem(VIEWED_KEY) || "[]"); } catch(e){ return []; } };
function recordViewed(id){
  try {
    const v = getViewed().filter(x => x !== id);
    v.unshift(id);
    localStorage.setItem(VIEWED_KEY, JSON.stringify(v.slice(0, 20)));
  } catch(e){ /* storage unavailable: viewed interests just stay empty */ }
}
function urlBase64ToUint8Array(b64){
  const pad = "=".repeat((4 - b64.length % 4) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}
let pushReg = null;
/* Only the site's own domain may register a service worker. A registration made
   on the old GitHub Pages host (where the site lived before the domain) shows
   that origin on every notification it delivers, and one of those is still
   alive on a phone. On any other host we register nothing and drop whatever is
   there. */
const SW_HOST_OK = /^(www\.)?ishtryemta\.com$/i.test(location.hostname);
function dropForeignRegistrations(){
  try {
    if ("serviceWorker" in navigator && navigator.serviceWorker.getRegistrations) {
      navigator.serviceWorker.getRegistrations().then(rs => rs.forEach(r => r.unregister())).catch(()=>{});
    }
  } catch(e){}
}
async function getPushReg(){
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return null;
  if (!SW_HOST_OK) { dropForeignRegistrations(); return null; }
  try {
    pushReg = pushReg || await navigator.serviceWorker.register("sw.js");
    return pushReg;
  } catch(e){ return null; }
}
/* Re-POST the current subscription + followed/viewed lists so the server
   always knows the user's current interests. Silent no-op when push is
   unsupported or not enabled — the local bell alerts still work. */
async function syncPushSubscription(){
  try {
    const reg = await getPushReg();
    if (!reg) return false;
    const sub = await reg.pushManager.getSubscription();
    if (!sub) return false;
    const res = await fetch(WORKER_URL + "/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subscription: sub.toJSON(), productIds: getAlerts(), interests: getViewed() }),
    });
    return res.ok;
  } catch(e){ return false; }
}
/* A bell tap with notifications off is a follow the server never sees. Ask for
   permission right there instead of silently storing it (owner order
   2026-12-19). With notifications already on, this just re-sends the list. */
async function offerEnableOnFollow(){
  try {
    const reg = await getPushReg();
    const sub = reg ? await reg.pushManager.getSubscription() : null;
    if (sub) { await syncPushSubscription(); return; }
    if (window.Notification && Notification.permission === "denied") return; /* nothing the page can offer */
    if (window.__ishtryemtaNotifyCard) window.__ishtryemtaNotifyCard();
  } catch(e){ /* the bell itself must never fail */ }
}

function esc(s){ return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }

function buildFilters(){
  const catBox = document.getElementById("catFilters");
  catBox.querySelectorAll(".chip").forEach(el => el.remove());
  CATS.forEach(c => {
    const b = document.createElement("button");
    b.className = "chip" + (c.id === activeCat ? " active" : "");
    b.setAttribute("aria-pressed", c.id === activeCat ? "true" : "false");
    b.textContent = c.label;
    b.onclick = () => { activeCat = c.id; interacted = true; buildFilters(); render(); };
    catBox.appendChild(b);
  });
  const vBox = document.getElementById("verdictFilters");
  vBox.querySelectorAll(".chip").forEach(el => el.remove());
  VERDICTS.forEach(v => {
    const b = document.createElement("button");
    b.className = "chip gold" + (v.id === activeVerdict ? " active" : "");
    b.setAttribute("aria-pressed", v.id === activeVerdict ? "true" : "false");
    b.textContent = v.label;
    b.onclick = () => { activeVerdict = v.id; interacted = true; buildFilters(); render(); };
    vBox.appendChild(b);
  });
}

function render(keepCount){
  if (!PRODUCTS.length) return;   /* catalogue not here yet — nothing to draw */
  const grid = document.getElementById("grid");
  const alerts = getAlerts();
  const qWords = normQuery(query).split(" ").filter(Boolean).flatMap(w => splitNum(w)).map(stem).filter(Boolean);
  const qNorm = normQuery(query).replace(/\s+/g, " ").trim();
  const qAcc = qWords.some(w => ACC_WORDS.some(a => a.startsWith(w) || w.startsWith(a)));
  let list = PRODUCTS.filter(p => {
    if (activeCat !== "all" && p.cat !== activeCat) return false;
    if (activeVerdict === "buy" && p.verdict !== "buy") return false;
    if (activeVerdict === "wait" && p.verdict !== "wait") return false;
    /* Search: every query word must still match somewhere (prefix of a token,
       so "1500 وات" finds the heaters but not a watch whose model merely
       contains "1500"), but the result is now SCORED instead of pass/fail:
       a name match (6 exact / 4 prefix) beats a spec, category, id or store
       match (2 / 1); an exact number in the name (+2) beats "15W"; the whole
       query as a contiguous phrase in the name (+5) beats a scattered match;
       all words in the name (+3) beats all words scattered. An accessory word
       in the name quarters the score unless the query is itself about an
       accessory. */
    if (!qWords.length) { p._score = 0; return true; }
    let score = 0;
    for (const w of qWords) {
      const hit = wordHit(p, w);
      if (!hit) { p._score = 0; return false; }
      score += hit;
      if (/^\d+$/.test(w) && p._rawToks.includes(w)) score += 2;
    }
    if (qWords.every(w => p._nameToks.some(t => t.startsWith(w)))) score += 3;
    if (qNorm && p._nameNorm.includes(qNorm)) score += 5;
    if (!qAcc && ACC_WORDS.some(a => p._nameToks.includes(a))) score = score * 0.25;
    p._score = score;
    return true;
  });
  /* A model query must never be answered with an accessory: if every local hit
     is a case, charger, cable or holder, drop them and let the live Noon search
     answer instead (a query that asks for an accessory, such as «كفر ايفون»,
     keeps its hits). */
  if (qWords.length && !qAcc) {
    const keep = list.filter(p => !ACC_WORDS.some(a => p._nameToks.includes(a)));
    list = keep.length ? keep : [];
  }
  /* Sort NEVER hides products — it only reorders the filtered list. */
  const lowVal = p => { const v = lowestFresh(p); return isFinite(v) ? v : null; };
  const nullsLast = (x, y, cmp) => {
    if (x === null && y === null) return 0; if (x === null) return 1; if (y === null) return -1; return cmp(x, y);
  };
  const sortCmp = (a, b) => {
    if (sortMode === "drop") return (b.dropPct || 0) - (a.dropPct || 0);
    if (sortMode === "low") return nullsLast(lowVal(a), lowVal(b), (x, y) => x - y);
    if (sortMode === "high") return nullsLast(lowVal(a), lowVal(b), (x, y) => y - x);
    return 0;
  };
  /* With a query the match score leads, so the phone comes before its case;
     the chosen sort only breaks ties and never buries the best match. */
  list.sort((a, b) => ((qWords.length ? (b._score || 0) - (a._score || 0) : 0) || sortCmp(a, b)));
  /* The count shows only when there are results — never "لقيت 0 منتج"
     (owner order 2026-12-13: the customer is never told there are no
     results). The empty state promises nothing below: while the live
     search loads its own loading line shows, and if it comes back empty
     real catalog suggestions appear under «شوف دول عندنا». */
  const unfiltered = !query.trim() && activeCat === "all" && activeVerdict === "all";
  document.getElementById("resultsCount").textContent = !list.length ? ""
    : (unfiltered && !fullLoaded)
    ? "عرض " + totalCount + " منتج — كل الأسعار بالجنيه المصري"
    : list.length === PRODUCTS.length
    ? "عرض " + list.length + " منتج — كل الأسعار بالجنيه المصري"
    : "لقيت " + list.length + " منتج من أصل " + PRODUCTS.length;
  /* Live Noon search used to fire only when the catalog returned NOTHING, so
     a query that returned accessories never reached it. It now also fires when
     no catalog product has the whole query in its NAME (strong === 0), and the
     live cards merge in below the local ones instead of replacing them. */
  const strong = qWords.length
    ? list.filter(p => qWords.every(w => p._nameToks.some(t => t.startsWith(w)))).length : 0;
  updateLive(list.length, strong);
  if (!list.length){ grid.innerHTML = query.trim() ? "" : '<div class="empty">جرّب كلمة مختلفة أو غيّر الفلتر.</div>'; currentList = []; shownCount = 0; return; }
  /* Cards are built in chunks, not all 845 in one innerHTML pass (2026-12-19):
     one pass built 27k DOM nodes and blocked the main thread for seconds on a
     phone. The first chunk paints, the sentinel after the grid pulls the next
     one in as the shopper scrolls. Search, filters, sort and the verdict all
     still run over every product — they work on the data, not on the DOM. */
  currentList = unfiltered ? homeOrder(list) : list;
  shownCount = 0;
  grid.innerHTML = "";
  const chunk = "IntersectionObserver" in window ? Math.min(keepCount || CHUNK, list.length) : list.length;
  appendCards(chunk);
  fillViewport();
}

let currentList = [], shownCount = 0;
const CHUNK = 24;
let gridSentinel = null;

/* The homepage reads as variety, not as a phone shop (owner 2026-12-21):
   one or two cards per category, comparison rows first, rotating daily from a
   date seed. Same rule as home_lead() in build.py, which paints the first
   screen before this ever runs. */
const HOME_CATS = ["phones","laptops","screens","big","home","kitchen","tools","fashion-women","fashion-men","shoes","bags","jewellery","beauty","gaming"];
function homeSeed(){ const d = new Date(); return d.getFullYear() + "-" + (d.getMonth()+1) + "-" + d.getDate(); }
function homeHash(id){
  const s = homeSeed() + "|" + id;
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return h;
}
function homeLead(list, perCat, total){
  perCat = perCat || 2; total = total || 24;
  const hasPrice = p => (p.prices || []).some(x => x.price);
  const picks = [], seen = new Set();
  const pools = {};
  for (const cat of HOME_CATS){
    const pool = list.filter(p => p.cat === cat && hasPrice(p));
    const cmp = pool.filter(p => p.compare).sort((a,b) => homeHash(a.id) - homeHash(b.id));
    const rest = pool.filter(p => !p.compare).sort((a,b) => homeHash(a.id) - homeHash(b.id));
    pools[cat] = cmp.concat(rest).slice(0, perCat);
  }
  /* one per category before any category gets its second, so the first row is
     twelve different things (owner 2026-12-21) */
  for (let round = 0; round < perCat; round++){
    for (const cat of HOME_CATS){
      const row = pools[cat] || [];
      if (round < row.length && !seen.has(row[round].id)){ seen.add(row[round].id); picks.push(row[round]); }
      if (picks.length >= total) break;
    }
    if (picks.length >= total) break;
  }
  if (picks.length < total){
    for (const p of list.slice().sort((a,b) => homeHash(a.id) - homeHash(b.id))){
      if (!seen.has(p.id) && hasPrice(p)){ seen.add(p.id); picks.push(p); }
      if (picks.length >= total) break;
    }
  }
  return picks;
}
function homeOrder(list){
  const lead = homeLead(list);
  const ids = new Set(lead.map(p => p.id));
  return lead.concat(list.filter(p => !ids.has(p.id)));
}

function buildCard(p, alerts){
  {
    const low = lowestFresh(p);
    const card = document.createElement("article");
    card.className = "card";
    card.dataset.pid = p.id;
    const catLabel = (CATS.find(c => c.id === p.cat) || {label:""}).label;
    const watched = alerts.includes(p.id);
    const imgHtml = p.image ? '<a href="products/' + esc(p.id) + '.html"><img class="card-img" src="' + esc(p.image) + '" alt="" loading="lazy" /></a>' : "";
    // Card shows the price COMPARISON — the whole point of the store: every fresh
    // tracked retailer price, cheapest first, lowest row badged, plus the saving
    // vs the most expensive. Stale prices never appear on cards. Untracked
    // prices appear BELOW as display-only ("للعلم فقط") rows — no link, no
    // badge, never counted in the lowest price or the saving.
    const freshRows = p.prices.filter(x => !x.stale && !x.unavailable && x.inStock !== false);
    const trackedRows = freshRows.filter(x => !x.infoOnly).sort((a, b) => a.price - b.price);
    const infoRows = freshRows.filter(x => x.infoOnly && !x.amazon).sort((a, b) => a.price - b.price);
    const sortedRows = trackedRows;
    const lowRow = sortedRows.length ? sortedRows[0] : null;
    /* No tracked price (2026-12-17): show the best recorded store price as the
       headline instead of a dash, marked «آخر ظهور» when it is a stale one.
       The badge and the buy button still only ever follow a tracked price. */
    const anyRow = p.prices.filter(x => !x.unavailable && x.inStock !== false && x.price).sort((a, b) => a.price - b.price);
    const headline = lowRow || anyRow[0] || p.prices.filter(x => !x.unavailable && x.price).sort((a, b) => a.price - b.price)[0] || null;
    const lowTxt = isFinite(low) ? fmt(low) : (headline ? fmt(headline.price) : "—");
    const headlineStore = lowRow ? lowRow.store
      : (headline ? headline.store + (headline.inStock === false ? " · غير متوفر" : (headline.stale ? " · آخر ظهور" : "")) : "");
    const buyBtn = (lowRow && lowRow.buy) ? '<a class="buy-btn big" href="' + esc(lowRow.buy) + '" target="_blank" rel="noopener noreferrer nofollow sponsored">اشتري</a>' : "";
    const badge = p.verdict === "buy"
      ? '<span class="verdict-badge buy">✓ اشتري دلوقتي</span>'
      : (p.verdict === "wait" ? '<span class="verdict-badge wait">استنى</span>' : '');
    const shownAll = sortedRows.concat(infoRows).filter(x => !x.amazon);
    const shownLow = shownAll.length ? Math.min(...shownAll.map(x => x.price)) : null;
    const cmpRows = sortedRows.map((r, i) => {
      /* A store that pays us nothing in Egypt never takes a click: its name is
         plain text and only the price stays. */
      const storeHtml = (r.buy && r.pays !== false)
        ? '<a href="' + esc(r.buy) + '" target="_blank" rel="noopener noreferrer nofollow sponsored">' + esc(r.store) + '</a>'
        : esc(r.store);
      const lowBadge = (shownLow !== null && r.price === shownLow) ? '<span class="badge-lowest">أقل سعر معروض</span>' : "";
      const shipTag = r.shipIncl ? ' <span class="tag-ship">شامل الشحن لمصر</span>' : "";
      const warn = r.note ? '<details class="ship-warn"><summary>الشحن غالي</summary><div class="ship-warn-body">' + esc(r.note) + (r.usd ? ' • السعر محوّل من ' + esc(String(+r.usd)) + '$ بسعر ' + esc(r.fx ? String((+r.fx).toFixed(2)) : '') : '') + '</div></details>' : "";
      return '<div class="price-row"><span class="store">' + storeHtml + lowBadge + shipTag + '</span><span class="val">' + fmt(r.price) + ' <small>جنيه</small>' + condBadge(p) + '</span></div>' + warn;
    }).join("") + infoRows.map(r =>
      /* untracked = plain text, never an exit (owner rule 2026-12-21) */
      '<div class="price-row"><span class="store">' + esc(r.store) + ((shownLow !== null && r.price === shownLow) ? '<span class="badge-lowest">أقل سعر معروض</span>' : "") + '</span><span class="val">' + fmt(r.price) + ' <small>جنيه</small></span></div>'
    ).join("") + p.prices.filter(x => x.amazon && x.buy && !x.unavailable).map(r =>
      /* Amazon policy 2026-12-17: tracked button, no price, no badge. */
      '<div class="price-row amz-row"><span class="store">' + esc(r.store) + (r.inStock === false ? ' <span class="tag-stale">(غير متوفر)</span>' : "") + '</span><span class="val"><a class="buy-btn amz" href="' + esc(r.buy) + '" target="_blank" rel="noopener noreferrer nofollow sponsored">شوف السعر على أمازون</a></span></div>'
    ).join("");
    const saveLine = sortedRows.length > 1
      ? '<div class="save-line">وفّر ' + fmt(sortedRows[sortedRows.length - 1].price - sortedRows[0].price) + ' جنيه عن أغلى سعر (' + esc(sortedRows[sortedRows.length - 1].store) + ')</div>'
      : "";
    card.innerHTML =
      imgHtml +
      '<div class="card-top"><span class="cat">' + esc(catLabel) + '</span>' +
      '<button class="watch-btn' + (watched ? " on" : "") + '" data-id="' + esc(p.id) + '" title="نبّهني لو السعر نزل" aria-label="تنبيه سعر">' + BELL_SVG + '</button>' +
      '<button class="share-btn" type="button" data-id="' + esc(p.id) + '" data-name="' + esc(p.name) + '" data-price="' + (isFinite(low) ? fmt(low) : "") + '" data-store="' + (lowRow ? esc(lowRow.store) : "") + '" data-verdict="' + esc(p.verdict) + '" title="شارك المنتج" aria-label="شارك المنتج">' + SHARE_SVG + '</button></div>' +
      '<h2><a class="card-name" href="products/' + esc(p.id) + '.html" title="' + esc(p.name) + '">' + esc(clampName(p.name, 62)) + '</a></h2>' +
      '<div class="price-line"><b>' + lowTxt + ' <small>جنيه</small></b>' + condBadge(p) + '<span class="store">' + esc(headlineStore) + '</span></div>' +
      '<div class="prices">' + cmpRows + '</div>' + saveLine +
      '<div class="card-actions">' + buyBtn + badge + '</div>';
    return card;
  }
}

/* Append the next `n` cards of the current filtered list. */
function appendCards(n){
  const grid = document.getElementById("grid");
  if (!grid || !currentList.length) return;
  const alerts = getAlerts();
  const end = Math.min(currentList.length, shownCount + n);
  if (end <= shownCount) return;
  const frag = document.createDocumentFragment();
  for (let i = shownCount; i < end; i++) frag.appendChild(buildCard(currentList[i], alerts));
  shownCount = end;
  grid.appendChild(frag);
}

/* A 1px marker after the grid: when it comes near the viewport the next chunk
   is appended. Browsers without IntersectionObserver get every card at once,
   exactly as before. */
function gridMore(){
  if (gridSentinel) return;
  const grid = document.getElementById("grid");
  if (!grid) return;
  gridSentinel = document.createElement("div");
  gridSentinel.id = "gridMore";
  gridSentinel.setAttribute("aria-hidden", "true");
  grid.insertAdjacentElement("afterend", gridSentinel);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(es => {
      if (es.some(e => e.isIntersecting)) { appendCards(CHUNK); fillViewport(); }
    }, { rootMargin: "800px 0px" }).observe(gridSentinel);
  }
}

/* If the sentinel is already in view after a render (short list, restored
   scroll position), keep filling until it is not — otherwise a new, longer
   list would sit at one chunk until the shopper scrolled away and back. */
function fillViewport(){
  if (!gridSentinel) return;
  let guard = 0;
  while (shownCount < currentList.length && guard++ < 80) {
    if (gridSentinel.getBoundingClientRect().top > window.innerHeight + 800) break;
    appendCards(CHUNK);
  }
}

/* One delegated handler for the bell on every card, including the cards that
   arrive later — they are no longer bound one by one after a full render. */
function bindGrid(){
  const grid = document.getElementById("grid");
  if (!grid) return;
  grid.addEventListener("click", ev => {
    const btn = ev.target && ev.target.closest ? ev.target.closest(".watch-btn") : null;
    if (!btn) return;
    const id = btn.dataset.id;
    let a = getAlerts();
    if (a.includes(id)) a = a.filter(x => x !== id); else a.push(id);
    saveAlerts(a);
    offerEnableOnFollow();
    if (fullLoaded) { const keep = Math.max(shownCount, CHUNK); render(keep); }
    else btn.classList.toggle("on", a.includes(id));
    updateBell();
  });
}

/* Live search — NOON + JUMIA-TRACKED-ONLY, automatic (owner orders
   2026-12-13 18:35/18:36, amended 18:48): the customer types in our
   search; local catalog results show instantly. Only when local results
   are ZERO does the live search start by itself (short debounce, no
   button of any kind — there is no external search button anywhere on
   the page) and cards appear inside our page under «نتائج مباشرة من نون
   وجوميا». Every card's buy button is tracked only: Noon = product URL +
   our affiliate UTM, Jumia = harvested jmia.io deep link; anything else
   is dropped here too (defense in depth — the Worker already filters).
   If both sources fail or return nothing tracked, real catalog
   suggestions show under «شوف دول عندنا» instead — never a
   zero-results message and never a promise of results below that
   are not actually there (owner order 2026-12-13). */
/* Empty live search -> real catalog suggestions, never a dead end:
   closest partial matches first (any query word matching a product
   token), then today's deals (verdict "buy", biggest price drop
   first) filling up to 8 cards. Cards are normal catalog cards:
   tracked buy buttons only, info-only rows display-only. */
function showSuggestions(q, failed){
  const wrap = document.getElementById("liveWrap");
  const liveGrid = document.getElementById("liveGrid");
  const title = document.getElementById("liveTitle");
  const qWords = normQuery(q).split(" ").filter(Boolean).flatMap(w => splitNum(w)).map(stem).filter(Boolean);
  const usable = p => isFinite(lowestFresh(p));
  /* Suggestions are the last chance to answer the query, so they use the same
     weighting as the grid (name beats spec, accessories down) and they must
     answer the NOUN the shopper typed: if anything carries the main word in
     its name, only those are offered. «آيفون 15» used to suggest a 15-inch
     laptop and a 15 kg dumbbell set. */
  const qAcc = qWords.some(w => ACC_WORDS.some(a => a.startsWith(w) || w.startsWith(a)));
  const noun = qWords[0] || "";
  const scored = PRODUCTS.filter(usable).map(p => {
    let score = 0;
    for (const w of qWords) score += wordHit(p, w);
    if (!qAcc && ACC_WORDS.some(a => p._nameToks.includes(a))) score = score * 0.25;
    return {p: p, score: score, noun: !!noun && p._nameToks.some(t => t.startsWith(noun))};
  }).filter(x => x.score > 0);
  const withNoun = scored.filter(x => x.noun);
  const picks = (withNoun.length ? withNoun : scored)
    .sort((a, b) => b.score - a.score || (b.p.dropPct || 0) - (a.p.dropPct || 0))
    .map(x => x.p);
  const deals = PRODUCTS.filter(p => usable(p) && p.verdict === "buy" && !picks.includes(p))
    .sort((a, b) => (b.dropPct || 0) - (a.dropPct || 0));
  const list = picks.concat(deals).slice(0, 8);
  if (!list.length){
    /* Worker down and nothing close in the catalog: never leave the page
       blank. Say the live search is unavailable and send the shopper to the
       whole catalog. */
    if (!failed){ wrap.hidden = true; liveGrid.innerHTML = ""; return; }
    wrap.hidden = false;
    title.textContent = "نتائج نون وجوميا مش متاحة دلوقتي";
    liveGrid.innerHTML = '<div class="empty" style="padding:2px 0 6px">النتائج اللايف مش متاحة دلوقتي، بس المتجر شغال — <a href="/">اتفرج على كل المنتجات</a></div>';
    return;
  }
  wrap.hidden = false;
  /* Two different stories: «we have nothing close» and «the live search is
     down». The shopper should never be told the second one is the first. */
  title.textContent = failed ? "نتائج نون وجوميا مش متاحة دلوقتي" : "شوف دول عندنا";
  liveGrid.innerHTML = failed
    ? '<div class="empty" style="padding:2px 0 6px">النتائج اللايف مش متاحة دلوقتي — دي أقرب حاجة عندنا في المتجر</div>'
    : '<div class="empty" style="padding:2px 0 6px">جرّب كلمة مختلفة أو شوف أقرب حاجة عندنا</div>';
  list.forEach(p => {
    const low = lowestFresh(p);
    const trackedRows = p.prices.filter(x => !x.stale && !x.unavailable && x.inStock !== false && !x.infoOnly).sort((a, b) => a.price - b.price);
    const lowRow = trackedRows.length ? trackedRows[0] : null;
    const catLabel = (CATS.find(c => c.id === p.cat) || {label:""}).label;
    const imgHtml = p.image ? '<a href="products/' + esc(p.id) + '.html"><img class="card-img" src="' + esc(p.image) + '" alt="" loading="lazy" /></a>' : "";
    const buyBtn = (lowRow && lowRow.buy) ? '<a class="buy-btn big" href="' + esc(lowRow.buy) + '" target="_blank" rel="noopener noreferrer nofollow sponsored">اشتري</a>' : "";
    const badge = p.verdict === "buy"
      ? '<span class="verdict-badge buy">✓ اشتري دلوقتي</span>'
      : (p.verdict === "wait" ? '<span class="verdict-badge wait">استنى</span>' : '');
    const cmp = cmpRowsHtml(p, "__none__");
    const card = document.createElement("article");
    card.className = "card";
    card.dataset.pid = p.id;
    card.innerHTML = imgHtml +
      '<div class="card-top"><span class="cat">' + esc(catLabel) + '</span></div>' +
      '<h2><a class="card-name" href="products/' + esc(p.id) + '.html" title="' + esc(p.name) + '">' + esc(clampName(p.name, 62)) + '</a></h2>' +
      '<div class="price-line"><b>' + fmt(low) + ' <small>جنيه</small></b>' + condBadge(p) + '<span class="store">' + (lowRow ? esc(lowRow.store) : "") + '</span></div>' +
      (cmp ? '<div class="prices">' + cmp + '</div>' : "") +
      '<div class="card-actions">' + buyBtn + badge + '</div>';
    liveGrid.appendChild(card);
  });
}
let liveSeq = 0; // guards against stale responses while the user keeps typing
let liveTimer = null;
let liveDoneQ = ""; // query already loading/shown — re-renders never refetch it
function updateLive(localCount, strongCount){
  const wrap = document.getElementById("liveWrap");
  const liveGrid = document.getElementById("liveGrid");
  const title = document.getElementById("liveTitle");
  const q = query.trim();
  if (!q || (localCount > 0 && strongCount > 0)){
    liveSeq++; liveDoneQ = "";
    if (liveTimer) clearTimeout(liveTimer);
    title.textContent = "نتائج مباشرة من نون وجوميا";
    wrap.hidden = true; liveGrid.innerHTML = "";
    return;
  }
  if (q === liveDoneQ && !wrap.hidden) return; // already loading/shown for this exact query
  liveDoneQ = q;
  const seq = ++liveSeq;
  wrap.hidden = false;
  title.textContent = "نتائج مباشرة من نون وجوميا";
  liveGrid.innerHTML = '<div class="live-loading"><span class="live-spinner"></span>بنجيبلك نتائج مباشرة من نون وجوميا…</div>';
  if (liveTimer) clearTimeout(liveTimer);
  liveTimer = setTimeout(() => {
    if (seq !== liveSeq) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 6000);
    fetch(WORKER_URL + "/search?q=" + encodeURIComponent(q), { signal: ctrl.signal })
      .then(r => { if (!r.ok) throw new Error("worker " + r.status); return r.json(); })
      .then(data => {
        if (seq !== liveSeq) return; // a newer search superseded this one
        /* Noon = reference price only (owner 2026-12-22): accepted with
           no buyUrl and rendered with no button/link. Jumia still needs
           its tracked jmia.io deep link to appear at all. */
        const res = (data.results || []).filter(x =>
          (x.store === "noon" && x.price > 0) ||
          (x.store === "jumia" && x.buyUrl && x.buyUrl.indexOf("jmia.io") >= 0));
        if (!res.length){ showSuggestions(q); return; }
        res.sort((a, b) => a.price - b.price);
        title.textContent = "نتائج مباشرة من نون وجوميا • أقل سعر لايف: " + fmt(res[0].price) + " جنيه";
        liveGrid.innerHTML = "";
        res.forEach(x => {
          const card = document.createElement("article");
          card.className = "card";
          const img = x.image ? '<img class="card-img" src="' + esc(x.image) + '" alt="" loading="lazy" />' : "";
          const lowBadge = (x === res[0]) ? '<span class="badge-lowest">أقل سعر</span>' : "";
          /* If this Noon result is a product the catalog already carries,
             show the same product's other-platform prices underneath —
             tracked rows link, untracked rows are display-only. */
          const storeLabel = x.store === "jumia" ? "جوميا" : "نون";
          const match = catalogMatchFor(x.url || x.buyUrl);
          const cmp = match ? cmpRowsHtml(match, storeLabel) : "";
          const cmpBlock = cmp ? '<div class="prices">' + cmp + '</div>' : "";
          card.innerHTML = img +
            '<div class="card-top"><span class="cat">' + storeLabel + ' • مباشر</span></div>' +
            '<h2>' + esc(x.name) + '</h2>' +
            '<div class="price-line"><b>' + fmt(x.price) + ' <small>جنيه</small></b><span class="store">' + storeLabel + '</span>' + lowBadge + '</div>' +
            cmpBlock +
            (x.store === "noon"
              ? '<div class="card-actions"><span class="store">سعر نون للمقارنة بس</span></div>'
              : '<div class="card-actions"><a class="buy-btn big" href="' + esc(x.buyUrl) + '" target="_blank" rel="noopener noreferrer nofollow sponsored">اشتري</a></div>');
          liveGrid.appendChild(card);
        });
      })
      .catch(() => {
        if (seq !== liveSeq) return;
        showSuggestions(q, true);
      })
      .finally(() => clearTimeout(timer));
  }, 300);
}

function updateBell(){
  const a = getAlerts();
  const count = document.getElementById("bellCount");
  count.textContent = a.length;
  count.classList.toggle("hide", a.length === 0);
  const list = document.getElementById("alertsList");
  if (!a.length){ list.innerHTML = "<p>لسه مفيش منتجات متتابعة — دوس على زر الجرس في أي منتج عشان نتابع سعره.</p>"; return; }
  list.innerHTML = a.map(id => {
    const p = PRODUCTS.find(x => x.id === id);
    if (!p) return "";
    const low = lowestFresh(p);
    const lowTxt = isFinite(low) ? fmt(low) + " جنيه" : "لا يوجد سعر حي حالي";
    return '<div class="alert-item"><span><b>' + esc(p.name) + '</b><br>أقل سعر حالي: ' + lowTxt + '</span><button class="rm" data-id="' + esc(id) + '" aria-label="إزالة">✕</button></div>';
  }).join("");
  list.querySelectorAll(".rm").forEach(b => {
    b.onclick = () => { saveAlerts(getAlerts().filter(x => x !== b.dataset.id)); syncPushSubscription(); render(); updateBell(); };
  });
}

document.getElementById("bellBtn").onclick = () => {
  document.getElementById("alertsPanel").classList.toggle("open");
};

/* "فعّل الإشعارات" — request permission, create the push subscription, POST
   it to the Worker. Plain Arabic message on every failure — never silent. */
const pushBtn = document.getElementById("pushBtn");
const pushMsg = document.getElementById("pushMsg");
async function refreshPushUI(){
  if (!pushBtn) return;
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    pushBtn.disabled = true;
    pushBtn.textContent = "فعّل الإشعارات";
    pushMsg.textContent = "متصفحك مش بيدعم الإشعارات — جرّب كروم على أندرويد.";
    return;
  }
  try {
    const reg = await getPushReg();
    const sub = reg ? await reg.pushManager.getSubscription() : null;
    if (sub) {
      pushBtn.textContent = "✓ الإشعارات شغالة";
      pushBtn.disabled = true;
      pushMsg.textContent = "هتوصلك إشعارات لما سعر منتج من اللي بتتابعهم ينزل، حتى لو قفلت الموقع.";
    } else {
      pushBtn.textContent = "فعّل الإشعارات";
      pushBtn.disabled = false;
      pushMsg.textContent = "";
    }
  } catch(e){ pushMsg.textContent = "حصلت مشكلة في تفعيل الإشعارات — جرّب تاني."; }
}
if (pushBtn) pushBtn.onclick = async () => {
  pushMsg.textContent = "… مستني إذنك";
  try {
    const perm = await Notification.requestPermission();
    if (perm !== "granted") { pushMsg.textContent = "الإشعارات مقفولة — فعّلها من إعدادات المتصفح لو حابب."; return; }
    const reg = await getPushReg();
    if (!reg) { pushMsg.textContent = "متصفحك مش بيدعم الإشعارات."; return; }
    let sub = await reg.pushManager.getSubscription();
    if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(VAPID_PUBLIC_KEY) });
    const ok = await syncPushSubscription();
    if (ok) {
      pushBtn.textContent = "✓ الإشعارات شغالة";
      pushBtn.disabled = true;
      pushMsg.textContent = "تمام — هتوصلك إشعارات لما سعر منتج من اللي بتتابعهم ينزل.";
    } else {
      pushMsg.textContent = "اتسجلت على جهازك بس مقدرناش نحفظها على السيرفر — جرّب تاني.";
    }
  } catch(e){ pushMsg.textContent = "حصلت مشكلة — تأكد إنك موافق على الإشعارات وجرّب تاني."; }
};
refreshPushUI();
document.addEventListener("click", e => {
  if (!e.target.closest(".bell-wrap")) document.getElementById("alertsPanel").classList.remove("open");
});
const searchBtn = document.getElementById("searchBtn");
const searchInput = document.getElementById("searchInput");
/* QUERY LOG (2026-12-19): the warm cache is fed by what people actually
   search, not by a list we guessed. One beacon per distinct query per visit,
   after a pause, carrying the query text only - no IP, no session, nothing
   about the visitor. The worker keeps a counter; the warmer reads it. */
let _qlogTimer = null, _qlogSent = {};
function logQuery(q){
  const s = String(q || "").trim();
  if (s.length < 2 || s.length > 60 || _qlogSent[s]) return;
  _qlogSent[s] = 1;
  try {
    const url = WORKER_URL + "/qlog?q=" + encodeURIComponent(s);
    if (navigator.sendBeacon) navigator.sendBeacon(url);
    else fetch(url, { method: "POST", keepalive: true });
  } catch (e) { /* logging never blocks a search */ }
}
const doSearch = () => {
  query = searchInput.value; interacted = true; render();
  if (!query.trim()) { searchBtn.classList.remove("searched"); searchBtn.textContent = "ابحث"; }
  clearTimeout(_qlogTimer);
  if (query.trim().length >= 2) _qlogTimer = setTimeout(() => logQuery(query), 1200);
};
/* Pressing "ابحث" must FEEL like something happened (the old "دوّر" button
   re-rendered the same live results, so users thought it was broken):
   the button turns deep gold + "✓ تم البحث", and the page smooth-scrolls
   down to the results (live Noon results when shown, else the grid). */
searchBtn.onclick = () => {
  doSearch();
  logQuery(query);
  if (query.trim()) { searchBtn.classList.add("searched"); searchBtn.textContent = "✓ تم البحث"; }
  const target = (!document.getElementById("liveWrap").hidden)
    ? document.getElementById("liveWrap") : document.getElementById("grid");
  target.scrollIntoView({behavior: "smooth", block: "start"});
};
searchInput.addEventListener("input", doSearch);

/* Sort select: one choice at a time by nature; the chosen option carries a ✓ prefix so the active sort is unmistakable. */
const sortSelect = document.getElementById("sortSelect");
function syncSortOptions(){
  sortSelect.querySelectorAll("option").forEach(o => {
    o.textContent = (o.value === sortMode ? "✓ " : "") + (SORT_LABELS[o.value] || o.value);
  });
}
sortSelect.onchange = () => { sortMode = sortSelect.value; interacted = true; syncSortOptions(); render(); };
// Deep link: ?cat=<category id> preselects the category filter (used by product pages).
const _params = new URLSearchParams(location.search);
const _catParam = _params.get("cat");

let firstPainted = false;

function boot(){
  if (booted) return;
  booted = true;
  PRODUCTS = window.PDATA.products;
  totalCount = PRODUCTS.length;
  fullLoaded = true;
  indexCatalog();
  if (_catParam && CATS.some(c => c.id === _catParam)) { activeCat = _catParam; interacted = true; }
  if (interacted || !firstPainted) { buildFilters(); render(); }
  else {
    /* keep the cards already painted; the rest of the catalogue continues
       from card 13 as the shopper scrolls */
    currentList = homeOrder(PRODUCTS);
    shownCount = Math.min(FIRST_PRODUCTS.length, PRODUCTS.length);
    fillViewport();
  }
  updateBell();
}

/* Paint the first screen from the inline data, right now. */
function firstScreen(){
  PRODUCTS = FIRST_PRODUCTS;
  indexCatalog();
  bindGrid();
  gridMore();
  buildFilters();
  render();
  updateBell();
  firstPainted = true;
}
function catalogFailed(){
  const grid = document.getElementById("grid");
  if (grid && !booted) grid.innerHTML = '<div class="empty">مش قادرين نحمّل المنتجات دلوقتي — اسحب الصفحة عشان تحدّثها.</div>';
}
/* products/catalogue.js is a deferred script in <head>, so it downloads while
   the page parses. Start as soon as it is there (or when parsing finishes). */
(function loadCatalog(){
  const rc = document.getElementById("resultsCount");
  if (_catParam) { if (rc) rc.textContent = "بنحمّل المنتجات…"; }
  else firstScreen();
  function start(){
    if (window.PDATA && window.PDATA.products) { PRODUCTS = window.PDATA.products; boot(); }
    else if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
    else catalogFailed();
  }
  if (window.PDATA) start();
  else if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else setTimeout(start, 0);
})();
</script>"""

# Shared header widget (bell + «نبّهني لو سعره نزل» + push) for the pages that
# do not load the homepage app script: product pages and category pages. It uses
# the same localStorage keys and the same Worker payload as the homepage, so a
# price followed on a product page shows up in the homepage list and in push.
# __SW_PATH__ / __PRODUCT_HREF_PREFIX__ are per-page (both page types sit one
# directory deep); __PAGE_PRODUCT__ is the product the page is about, or null.
HEADER_JS = """<script>
(function(){
  var ALERT_KEY = "ishtryemta_alerts_v1";
  var NAME_KEY = "ishtryemta_alert_names_v1";
  var VIEWED_KEY = "ishtryemta_viewed_v1";
  var WORKER_URL = "https://ishtryemta-live.ishtryemta.workers.dev";
  var VAPID_PUBLIC_KEY = "__VAPID_PUBLIC_KEY__";
  var SW_PATH = "__SW_PATH__";
  var PRODUCT_HREF = "__PRODUCT_HREF_PREFIX__";
  var PAGE = __PAGE_PRODUCT__;
  var BELL_SVG = '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg>';

  function read(key, fallback){
    try { var v = JSON.parse(localStorage.getItem(key) || "null"); return v === null ? fallback : v; }
    catch(e){ return fallback; }
  }
  function getAlerts(){ var a = read(ALERT_KEY, []); return Array.isArray(a) ? a : []; }
  function getNames(){ var m = read(NAME_KEY, {}); return (m && typeof m === "object") ? m : {}; }
  function saveAlerts(a){
    try { localStorage.setItem(ALERT_KEY, JSON.stringify(a)); } catch(e){}
    try {
      var m = getNames();
      if (PAGE && PAGE.id && PAGE.name && a.indexOf(PAGE.id) !== -1) m[PAGE.id] = PAGE.name;
      localStorage.setItem(NAME_KEY, JSON.stringify(m));
    } catch(e){}
  }
  function esc(s){ return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }
  function urlBase64ToUint8Array(b64){
    var pad = "=".repeat((4 - b64.length % 4) % 4);
    var raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  var pushReg = null;
  /* Same rule as the homepage: a service worker only exists on ishtryemta.com.
     A registration on the old github.io address stamps that origin on every
     notification it delivers. */
  var SW_HOST_OK = /^(www\.)?ishtryemta\.com$/i.test(location.hostname);
  function getPushReg(){
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) return Promise.resolve(null);
    if (!SW_HOST_OK) {
      if (navigator.serviceWorker.getRegistrations) {
        navigator.serviceWorker.getRegistrations().then(function(rs){ rs.forEach(function(r){ r.unregister(); }); }).catch(function(){});
      }
      return Promise.resolve(null);
    }
    if (pushReg) return Promise.resolve(pushReg);
    return navigator.serviceWorker.register(SW_PATH).then(function(r){ pushReg = r; return r; }).catch(function(){ return null; });
  }
  function syncPush(){
    return getPushReg().then(function(reg){
      if (!reg) return false;
      return reg.pushManager.getSubscription().then(function(sub){
        if (!sub) return false;
        return fetch(WORKER_URL + "/subscribe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ subscription: sub.toJSON(), productIds: getAlerts(), interests: read(VIEWED_KEY, []) })
        }).then(function(r){ return r.ok; }).catch(function(){ return false; });
      }).catch(function(){ return false; });
    }).catch(function(){ return false; });
  }
  /* Same rule as the homepage bell: a follow with notifications off asks for
     permission right there, so the server actually learns what this visitor
     follows (owner order 2026-12-19). */
  function offerEnableOnFollow(){
    getPushReg().then(function(reg){
      if (!reg){ if (window.__ishtryemtaNotifyCard) window.__ishtryemtaNotifyCard(); return false; }
      return reg.pushManager.getSubscription().then(function(sub){
        if (sub) return syncPush();
        if (window.Notification && Notification.permission === "denied") return false; /* nothing the page can offer */
        if (window.__ishtryemtaNotifyCard) window.__ishtryemtaNotifyCard();
        return false;
      }).catch(function(){ return false; });
    }).catch(function(){ return false; });
  }

  var bellBtn = document.getElementById("bellBtn");
  var panel = document.getElementById("alertsPanel");
  var count = document.getElementById("bellCount");
  var list = document.getElementById("alertsList");
  var pushBtn = document.getElementById("pushBtn");
  var pushMsg = document.getElementById("pushMsg");
  var watchBtn = document.getElementById("pageWatch");
  var watchRow = watchBtn ? watchBtn.parentNode : null;
  /* Category pages carry no single product: drop the per-product row. */
  if (!PAGE && watchRow && watchRow.parentNode) watchRow.parentNode.removeChild(watchRow);

  function productHref(id){ return PRODUCT_HREF + id + ".html"; }

  function paintWatch(){
    if (!watchBtn || !PAGE) return;
    var on = getAlerts().indexOf(PAGE.id) !== -1;
    watchBtn.classList.toggle("on", on);
    watchBtn.setAttribute("aria-pressed", on ? "true" : "false");
    watchBtn.innerHTML = BELL_SVG + "<span>" + (on ? "✓ بتتابع سعره" : "نبّهني لو سعره نزل") + "</span>";
  }

  function updateBell(){
    if (!count || !list) return;
    var a = getAlerts();
    count.textContent = a.length;
    count.classList.toggle("hide", a.length === 0);
    if (!a.length){ list.innerHTML = "<p>لسه مفيش منتجات متتابعة — دوس على «نبّهني لو سعره نزل» في أي منتج عشان نتابع سعره.</p>"; return; }
    var names = getNames();
    list.innerHTML = a.map(function(id){
      var nm = names[id] || "منتج متابَع";
      return '<div class="alert-item"><span><a href="' + esc(productHref(id)) + '">' + esc(nm) + '</a></span>' +
             '<button class="rm" data-id="' + esc(id) + '" aria-label="إزالة">✕</button></div>';
    }).join("");
    list.querySelectorAll(".rm").forEach(function(b){
      b.onclick = function(){
        saveAlerts(getAlerts().filter(function(x){ return x !== b.dataset.id; }));
        updateBell(); paintWatch(); syncPush();
      };
    });
  }

  if (bellBtn && panel) bellBtn.onclick = function(){ panel.classList.toggle("open"); };
  document.addEventListener("click", function(e){
    if (panel && !e.target.closest(".bell-wrap")) panel.classList.remove("open");
  });

  if (watchBtn && PAGE) watchBtn.onclick = function(){
    var a = getAlerts();
    var on = a.indexOf(PAGE.id) !== -1;
    a = on ? a.filter(function(x){ return x !== PAGE.id; }) : a.concat([PAGE.id]);
    saveAlerts(a); paintWatch(); updateBell(); offerEnableOnFollow();
    if (panel && !on) panel.classList.add("open");
  };

  function refreshPushUI(){
    if (!pushBtn) return;
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)){
      pushBtn.disabled = true;
      pushMsg.textContent = "متصفحك مش بيدعم الإشعارات — جرّب كروم على أندرويد.";
      return;
    }
    getPushReg().then(function(reg){
      if (!reg){
        pushBtn.disabled = true;
        pushMsg.textContent = "متصفحك مش بيدعم الإشعارات — جرّب كروم على أندرويد.";
        return;
      }
      return reg.pushManager.getSubscription().then(function(sub){
        if (sub){
          pushBtn.textContent = "✓ الإشعارات شغالة";
          pushBtn.disabled = true;
          pushMsg.textContent = "هتوصلك إشعارات لما سعر منتج من اللي بتتابعهم ينزل، حتى لو قفلت الموقع.";
        }
      });
    }).catch(function(){});
  }
  if (pushBtn) pushBtn.onclick = function(){
    pushMsg.textContent = "… مستني إذنك";
    Notification.requestPermission().then(function(perm){
      if (perm !== "granted"){ pushMsg.textContent = "الإشعارات مقفولة — فعّلها من إعدادات المتصفح لو حابب."; return; }
      return getPushReg().then(function(reg){
        if (!reg){ pushMsg.textContent = "متصفحك مش بيدعم الإشعارات."; return; }
        return reg.pushManager.getSubscription().then(function(sub){
          return sub || reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(VAPID_PUBLIC_KEY) });
        }).then(function(){ return syncPush(); }).then(function(ok){
          if (ok){
            pushBtn.textContent = "✓ الإشعارات شغالة";
            pushBtn.disabled = true;
            pushMsg.textContent = "تمام — هتوصلك إشعارات لما سعر منتج من اللي بتتابعهم ينزل.";
          } else {
            pushMsg.textContent = "اتسجلت على جهازك بس مقدرناش نحفظها على السيرفر — جرّب تاني.";
          }
        });
      });
    }).catch(function(){ pushMsg.textContent = "حصلت مشكلة — تأكد إنك موافق على الإشعارات وجرّب تاني."; });
  };

  paintWatch();
  updateBell();
  refreshPushUI();
})();
</script>"""

# Service worker — served from the site root (sw.js). Handles push
# notifications (title = product name, body = new price) and opens the product
# page on tap. The fetch handler exists only so Chrome treats the site as
# installable (PWA install bar, owner order 2026-12-18): it caches NOTHING,
# prices must always load live from the network.
SW_TEMPLATE = """// ishtryemta service worker — price-alert push notifications + PWA install.
self.addEventListener("fetch", () => {
  /* No caching by design: prices must always come live from the network.
     This handler only satisfies Chrome's installability criteria. */
});
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = {}; }
  const title = data.title || "اشتري إمتى";
  const body = data.body || "في تحديث سعر على منتج بتتابعه";
  const url = data.url || "__SITE__";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: body,
      icon: new URL("icon-192.png", self.registration.scope).href,
      badge: new URL("icon-192.png", self.registration.scope).href,
      tag: "ishtryemta-" + (data.productId || "price"),
      data: { url: url },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "__SITE__";
  event.waitUntil(
    clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if (client.url === url && "focus" in client) return client.focus();
      }
      if (clients.openWindow) return clients.openWindow(url);
    })
  );
});
"""

HTML_TEMPLATE = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<script>
/* IN-APP BROWSER FIX (owner 2026-12-22): Facebook, Instagram, Messenger, TikTok and
   Line webviews block target="_blank" popups, so a store link tapped there did
   nothing. In those webviews open store links in the same tab instead. */
(function(){try{var ua=navigator.userAgent||"";if(!/FBAN|FBAV|FB_IAB|Instagram|Messenger|TikTok|Line\//i.test(ua))return;
document.addEventListener("click",function(e){var a=e.target&&e.target.closest?e.target.closest("a[href]"):null;if(!a)return;
var h=a.getAttribute("href")||"";if(!/^https?:/i.test(h))return;
if((a.getAttribute("target")||"")==="_blank"){e.preventDefault();window.location.href=h;}},true);}catch(err){}})();
</script>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="light dark" />
<link rel="icon" href="/favicon.ico" sizes="48x48" />
<link rel="icon" type="image/png" sizes="32x32" href="/icon-32.png" />
<link rel="icon" type="image/png" sizes="96x96" href="/icon-96.png" />
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
<link rel="icon" type="image/svg+xml" href="/icon.svg" />
<link rel="manifest" href="/manifest.json" />
<meta name="theme-color" content="#0a2540" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<meta name="description" content="__DESC__" />
<meta name="keywords" content="__KEYWORDS__" />
<meta name="robots" content="index, follow" />
<link rel="canonical" href="__SITE__" />
<meta property="og:type" content="website" />
<meta property="og:locale" content="ar_EG" />
<meta property="og:site_name" content="اشتري إمتى" />
<meta property="og:title" content="اشتري إمتى | مقارنة أسعار كل حاجة في مصر — أرخص سعر" />
<meta property="og:description" content="__DESC__" />
<meta property="og:url" content="__SITE__" />
<meta name="twitter:card" content="summary" />
<meta name="twitter:title" content="اشتري إمتى | اشتري امتى — مقارنة أسعار كل حاجة في مصر" />
<meta name="twitter:description" content="__DESC__" />
<meta name="mitgo-verification" content="84295fd1-ceb0-4038-a4b8-a4fc69963697" />
<meta name="mitgo-verification" content="593e5503-2aa3-4390-934a-456d9db3e7a0" />
<title>اشتري إمتى | اشتري امتى — مقارنة أسعار كل حاجة في مصر</title>
<!-- Speed (2026-12-19): the catalogue is fetched by the preload scanner as soon
     as the document starts parsing, not after it. -->
<script src="products/catalogue.js" defer></script>
__PRELOAD__
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap" rel="stylesheet" />
<script type="application/ld+json">
__JSONLD__
</script>
<script type="application/ld+json">
__SITEJSONLD__
</script>
__GA4__
__ADSENSE__
__CSS__
</head>
<body>

<header class="topbar">
  <div class="wrap topbar-in">
    <a class="brand" href="./">
      <span class="brand-mark">٪</span>
      <span class="brand-name">اشتري إمتى<small>دليلك لأسعار مصر — قارن قبل ما تدفع</small></span>
    </a>
    <a class="app-btn" href="Ishtryemta_App_v11.apk" download>نزّل التطبيق</a>
    <div class="bell-wrap">
      <button class="bell-top" id="bellBtn" title="تنبيهات الأسعار" aria-label="تنبيهات الأسعار"><svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg><span class="bell-count hide" id="bellCount">0</span></button>
      <div class="alerts-panel" id="alertsPanel">
        <h3>تنبيهات الأسعار بتاعتك</h3>
        <p>هننبهك هنا لما سعر منتج من اللي بتتابعهم ينزل. التنبيهات بتتحفظ على جهازك.</p>
        <button class="push-btn" id="pushBtn" type="button">فعّل الإشعارات</button>
        <p class="push-msg" id="pushMsg"></p>
        <div id="alertsList"></div>
      </div>
    </div>
  </div>
</header>

<section class="hero">
  <div class="wrap">
    <h1>اشتري <span class="gold">إمتى؟</span></h1>
    <p class="tagline">إحنا مش هنبيع لك المنتج — إحنا هنقولك تشتري إمتى</p>
    <div class="search-box">
      <input type="search" id="searchInput" placeholder="ابحث عن أي حاجة… مثال: ريدمي، كاسيو، عطر، لابتوب" aria-label="بحث" />
      <button id="searchBtn" type="button">ابحث</button>
    </div>
    <!-- Live search over the stores' own product feeds (2026-12-21): the
         catalogue is hand-picked, this searches thousands of garments the site
         has no page for. Inline style on purpose - the shared CSS block is
         inlined into every page, and this must not touch any other page. -->
    <p style="margin:12px 0 0;font-size:.92rem"><a href="/live/" style="color:var(--gold);font-weight:800;text-decoration:none">🔎 مش لاقي اللي بتدور عليه؟ ابحث في آلاف منتجات الهدوم والأحذية من محلات عالمية ←</a></p>
    <!-- Internal linking (2026-12-19): the chips under the search filter the
         grid, they do not lead anywhere. These are real links into the
         category pages, which carry every product with its price. -->
    <nav class="cat-links" aria-label="أقسام الأسعار">__CAT_PILLS__</nav>
  </div>
</section>

<!-- «نظام الشراكة» — ADD-ON (2026-12-05): ref chip, homepage only. Hidden
     unless a valid ?ref= partner link is active; logic in ref-partner.js. -->
<div id="ref-chip" class="refchip" hidden>وصلت من عند <span id="ref-name"></span> — الأسعار هنا بتوفّر لك فلوس</div>
<style>
</style>


<!-- «مشاركة المنتج» — المرحلة 1 (2026-12-06): تنسيق زر المشاركة، الرئيسية
     فقط — هنا وليس في CSS المشترك، حتى لا تتغير أي صفحة منتج. -->
<style>
.share-btn{border:1.5px solid var(--line);background:var(--surface);border-radius:10px;width:34px;height:34px;cursor:pointer;flex:none;display:grid;place-items:center;color:var(--muted);padding:0}
.share-btn svg{width:19px;height:19px}
.share-btn:hover{border-color:var(--gold);color:var(--gold-strong)}
.share-btn.done{border-color:var(--gold);background:var(--gold-soft);color:var(--green)}
/* «اتصفح بالأقسام» — internal linking (2026-12-19): a visible way from the
   homepage into the category pages, and a full map of them under the grid. */
.cat-links{display:flex;gap:8px;overflow-x:auto;padding:14px 0 2px;scrollbar-width:none;-ms-overflow-style:none}
.cat-links::-webkit-scrollbar{display:none}
.cat-links a{flex:none;border:1.5px solid rgba(255,255,255,.24);background:rgba(255,255,255,.10);border-radius:999px;padding:7px 14px;font-weight:700;color:#fff;text-decoration:none;font-size:.9rem;white-space:nowrap;line-height:1.2}
.cat-links a:hover{border-color:var(--gold);color:var(--gold)}
.cat-links b{color:rgba(255,255,255,.7);font-weight:600;font-size:.8rem;margin-inline-start:5px}
</style>


<main class="wrap">
  <div class="filters cat-strip" id="catFilters" role="group" aria-label="التصنيفات"></div>
  <div class="filters toolbar" role="group" aria-label="تصفية وترتيب">
    <div class="filters" id="verdictFilters" role="group" aria-label="توصيتنا">
      <span class="filters-label">توصيتنا:</span>
    </div>
    <div class="filters sort-row" role="group" aria-label="الترتيب">
      <span class="filters-label sort-label">ترتيب:</span>
    <select id="sortSelect" aria-label="ترتيب المنتجات">
      <option value="default" selected>✓ الافتراضي</option>
      <option value="drop">أكبر نزول في السعر</option>
      <option value="low">أقل سعر أولاً</option>
      <option value="high">أعلى سعر أولاً</option>
    </select>
    </div>
  </div>
  <p class="results-count" id="resultsCount"></p>
  <div class="grid" id="grid"></div>
  __AD_HOME__
  <div id="liveWrap" hidden>
    <h2 class="live-title" id="liveTitle">نتائج مباشرة من نون وجوميا</h2>
    <div class="grid" id="liveGrid"></div>
  </div>

  <section class="how">
    <h2>إزاي بنطلع توصيتنا؟</h2>
    <div class="steps">
      <div class="step"><b><span>1.</span> بنقارن الأسعار</b><p>سعر نفس المنتج من أكتر من متجر.</p></div>
      <div class="step"><b><span>2.</span> بنشوف اتجاه السعر</b><p>نازل أو في عرض حقيقي؟ اشتري دلوقتي.</p></div>
      <div class="step"><b><span>3.</span> بنقولك استنى لما يستاهل</b><p>السعر طالع أو الفرق كبير؟ استنى.</p></div>
    </div>
  </section>
</main>

<footer>
  <div class="wrap">
    <nav class="catnav" aria-label="تصنيفات الأسعار">
      <p><b>أسعار التصنيفات في مصر:</b> __CAT_NAV__</p>
    </nav>
    <nav class="catnav" aria-label="أسعار الماركات والمقارنات">
      <p><b>الأسعار واحدة واحدة:</b> <a href="cheapest.html">أرخص الأسعار في كل قسم</a> · <a href="drops.html">أسعار نزلت</a> · <a href="brand/index.html">أسعار الماركات</a> · <a href="compare/index.html">مقارنات بين المنتجات</a></p>
    </nav>
    <p><b>اشتري إمتى</b> — دليل أسعار مستقل. روابط تسوق: قد نربح عمولة بدون زيادة عليك.</p>
    __AMAZON_NOTE__
    <p><a href="guides/">أدلة الشراء</a> · <a href="editorial-policy.html">السياسة التحريرية</a> · <a href="about.html">من نحن</a> · <a href="contact.html">اتصل بنا</a> · <a href="privacy.html">سياسة الخصوصية</a> · <a href="terms.html">الشروط والأحكام</a></p>
  </div>
</footer>
<style>.catnav a{display:inline-block;margin:0 0 6px 10px;font-weight:700}</style>

<script src="ref-partner.js" defer></script>
<script src="share.js" defer></script>
<!-- «تثبيت الموقع والإشعارات» (2026-12-18): كارت تنبيهات الأسعار + بار التثبيت، منطقهم في pwa-prompt.js -->
<script src="pwa-prompt.js" defer></script>
__AD_PUSH__
<script>
/* Homepage ad card (2026-12-20): the catalogue is an endless grid, so a unit
   parked after it is never reached. The same slot moves itself into the grid
   after the eighth card instead - on a search the grid holds the results, so
   the same unit serves the search page too. It is moved, never re-created, so
   a filled unit keeps its frame. */
(function(){
  var g = document.getElementById("grid"), w = document.getElementById("adHome");
  if (!g || !w) return;
  function place(){
    var kids = Array.prototype.filter.call(g.children, function(c){ return c !== w; });
    if (!kids.length) return;
    if (kids.length > 8) {
      if (w.nextElementSibling !== kids[8]) g.insertBefore(w, kids[8]);
    } else if (w.parentNode !== g) {
      g.appendChild(w);
    }
  }
  place();
  try { new MutationObserver(place).observe(g, { childList: true }); } catch(e){}
})();
</script>
__JS__
</body>
</html>
"""

PRODUCT_TEMPLATE = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<script>
/* IN-APP BROWSER FIX (owner 2026-12-22): Facebook, Instagram, Messenger, TikTok and
   Line webviews block target="_blank" popups, so a store link tapped there did
   nothing. In those webviews open store links in the same tab instead. */
(function(){try{var ua=navigator.userAgent||"";if(!/FBAN|FBAV|FB_IAB|Instagram|Messenger|TikTok|Line\//i.test(ua))return;
document.addEventListener("click",function(e){var a=e.target&&e.target.closest?e.target.closest("a[href]"):null;if(!a)return;
var h=a.getAttribute("href")||"";if(!/^https?:/i.test(h))return;
if((a.getAttribute("target")||"")==="_blank"){e.preventDefault();window.location.href=h;}},true);}catch(err){}})();
</script>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="light dark" />
<link rel="icon" href="/favicon.ico" sizes="48x48" />
<link rel="icon" type="image/png" sizes="32x32" href="/icon-32.png" />
<link rel="icon" type="image/png" sizes="96x96" href="/icon-96.png" />
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
<link rel="icon" type="image/svg+xml" href="/icon.svg" />
<link rel="manifest" href="/manifest.json" />
<meta name="theme-color" content="#0a2540" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<meta name="description" content="__DESC__" />
<meta name="robots" content="__ROBOTS__" />
<link rel="canonical" href="__CANONICAL__" />
<meta property="og:type" content="product" />
<meta property="og:locale" content="ar_EG" />
<meta property="og:site_name" content="اشتري إمتى" />
<meta property="og:title" content="__TITLE__" />
<meta property="og:description" content="__DESC__" />
<meta property="og:url" content="__CANONICAL__" />
__OG_IMAGE__
<meta name="twitter:card" content="summary" />
<meta name="twitter:title" content="__TITLE__" />
<meta name="twitter:description" content="__DESC__" />
<title>__TITLE__</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap" rel="stylesheet" />
<script type="application/ld+json">
__JSONLD__
</script>
<script type="application/ld+json">
__JSONLD2__
</script>
__GA4__
__ADSENSE__
__CSS__
<style>
.ask{font-family:"Cairo",sans-serif;font-size:1.35rem;line-height:1.35;margin:22px 0 6px}
.answer{margin:0 0 4px;max-width:640px;font-size:1.02rem}
.prod-page h1,.prod-page .crumb,.prod-page .ask{overflow-wrap:anywhere;word-break:break-word}
.ref-prices{max-width:640px;margin:18px 0}.ref-note{color:var(--muted);font-size:.9rem}.ref-lowest{font-weight:700}
</style>
</head>
<body>
<header class="topbar">
  <div class="wrap topbar-in">
    <a class="brand" href="../index.html">
      <span class="brand-mark">٪</span>
      <span class="brand-name">اشتري إمتى<small>دليلك لأسعار مصر — قارن قبل ما تدفع</small></span>
    </a>
    <a class="app-btn" href="../Ishtryemta_App_v11.apk" download>نزّل التطبيق</a>
    <div class="bell-wrap">
      <button class="bell-top" id="bellBtn" title="تنبيهات الأسعار" aria-label="تنبيهات الأسعار"><svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg><span class="bell-count hide" id="bellCount">0</span></button>
      <div class="alerts-panel" id="alertsPanel">
        <h3>تنبيهات الأسعار بتاعتك</h3>
        <p>هننبهك هنا لما سعر منتج من اللي بتتابعهم ينزل. التنبيهات بتتحفظ على جهازك.</p>
        <div class="watch-row"><button class="watch-btn" id="pageWatch" type="button" aria-pressed="false"><svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2zm-2 1H8v-6c0-2.48 1.51-4.5 4-4.5s4 2.02 4 4.5v6z"/></svg><span>نبّهني لو سعره نزل</span></button></div>
        <button class="push-btn" id="pushBtn" type="button">فعّل الإشعارات</button>
        <p class="push-msg" id="pushMsg"></p>
        <div id="alertsList"></div>
      </div>
    </div>
  </div>
</header>
<div id="ref-chip" class="refchip" hidden>وصلت من عند <span id="ref-name"></span> — الأسعار هنا بتوفّر لك فلوس</div>
<main class="wrap prod-page" data-pid="__PID__">
  <p class="crumb"><a href="../index.html">الرئيسية</a> / <a href="../category/__CAT__.html">__CAT_LABEL__</a> / __NAME__</p>
  <h1>__H1__</h1>
  <p class="fullname">__NAME__</p>
  <p class="spec">__SPEC__</p>
  __IMG__
  <div class="prices" style="max-width:640px">__PRICE_ROWS__</div>
  __ANSWER__
  __VERDICT__
  <section class="ref-prices" id="refPrices" hidden>
    <h2>أسعار مرجعية من متاجر مصرية</h2>
    <p class="ref-note">للعلم فقط ومن غير روابط شراء — الشراء من أزرار المتاجر المتتبعة فوق. الصياغة الصح: أقل سعر بين المصادر اللي اتفحصت، مش ضمان أقل سعر في مصر.</p>
    <div id="refRows"></div>
    <p class="ref-lowest" id="refLowest"></p>
  </section>
  <script>
  (function(){
    var pid = "__PID__";
    var box = document.getElementById("refPrices");
    var rows = document.getElementById("refRows");
    var low = document.getElementById("refLowest");
    function fmt(n){ return Number(n).toLocaleString("ar-EG"); }
    function when(iso){
      try { return new Date(iso).toLocaleString("ar-EG",{timeZone:"Africa/Cairo",dateStyle:"medium",timeStyle:"short"}); }
      catch(e){ return iso; }
    }
    fetch("https://ishtryemta-live.ishtryemta.workers.dev/ref-prices?id=" + encodeURIComponent(pid))
      .then(function(r){ return r.ok ? r.json() : null; })
      .then(function(d){
        if (!d || !d.sources) return;
        d.sources.forEach(function(s){
          var row = document.createElement("div"); row.className = "price-row";
          var name = document.createElement("span"); name.className = "store";
          name.textContent = s.label + " — للعلم فقط";
          var val = document.createElement("span"); val.className = "val";
          if (s.status === "checked" && s.price) {
            var stock = s.stock === "in" ? "متوفر" : (s.stock === "out" ? "غير متوفر" : "التوفر مش مؤكد");
            val.textContent = fmt(s.price) + " جنيه · " + stock + " · اتفحص " + when(s.checked_at);
          } else if (s.status === "not_found") {
            val.textContent = "مش موجود عند المصدر · اتفحص " + when(s.checked_at);
          } else {
            val.textContent = "ما اتفحصتش — " + (s.reason || "المصدر ما ردش");
          }
          row.appendChild(name); row.appendChild(val); rows.appendChild(row);
        });
        if (d.lowest) {
          low.textContent = d.phrase + ": " + fmt(d.lowest.price) + " جنيه عند " + d.lowest.label +
            " (اتفحص " + when(d.lowest.checked_at) + "). السعر النهائي هو سعر المتجر وقت الشراء.";
        } else {
          low.textContent = "مفيش مصدر مرجعي مؤكد التوفر والسعر النقدي في الفحص ده.";
        }
        box.hidden = false;
      })
      .catch(function(){ /* reference section stays hidden on failure */ });
  })();
  </script>
  <p class="checked">__CHECKED_AR__ • الأسعار بتتغير بسرعة — السعر النهائي هو سعر المتجر وقت الشراء</p>
  __AD_TOP__
  __VS__
  __SEO_MODEL_LINK__
  <section class="related">
    <h2>منتجات مشابهة</h2>
    __RELATED__
  </section>
  __AD_BOTTOM__
  <p><a href="../category/__CAT__.html">← شوف كل __CAT_LABEL__</a> | <a href="../index.html">← رجوع للمتجر</a></p>
</main>
<footer>
  <div class="wrap">
    <p><b>اشتري إمتى</b> — دليل أسعار مستقل. روابط تسوق: قد نربح عمولة بدون زيادة عليك.</p>
    __AMAZON_NOTE__
    <p><a href="../guides/">أدلة الشراء</a> · <a href="../editorial-policy.html">السياسة التحريرية</a> · <a href="../about.html">من نحن</a> · <a href="../contact.html">اتصل بنا</a> · <a href="../privacy.html">سياسة الخصوصية</a> · <a href="../terms.html">الشروط والأحكام</a></p>
  </div>
</footer>
<script>
// Track this product as recently viewed (push "interests") + register the
// service worker so price alerts keep working after the site is closed.
(function(){
  try {
    var KEY = "ishtryemta_viewed_v1";
    var v = JSON.parse(localStorage.getItem(KEY) || "[]").filter(function(x){ return x !== "__PID__"; });
    v.unshift("__PID__");
    localStorage.setItem(KEY, JSON.stringify(v.slice(0, 20)));
  } catch(e){}
  if ("serviceWorker" in navigator && /^(www\.)?ishtryemta\.com$/i.test(location.hostname)) {
    navigator.serviceWorker.register("../sw.js").catch(function(){});
  }
})();
</script>
__HEADER_JS__
__AD_PUSH__
<script src="../pwa-prompt.js" defer></script>
<script src="../ref-partner.js" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Partner page (2026-12-19). Not linked from the site, noindex, and it only
# renders its content when the URL carries ?k=<key>. Numbers come from two
# places: the GA4 events ref-partner.js fires (ref_visit on arrival,
# ref_outbound on every tagged Noon/Jumia buy click, both carrying the ref,
# so a partner's numbers survive the 30-day cookie and a different device),
# and the per-platform totals in affiliate-data.json. Sales are only ever what
# the affiliate dashboards report; nothing here is estimated.
# ---------------------------------------------------------------------------
def build_partners_page():
    """Private partner page.

    The maths the owner specified: a partner's share is a percentage of the
    commission WE earn from that partner's clicks, never a percentage of the
    product price. A 10,000 EGP product at a 10% commission earns 1,000; a
    partner on 2% gets 20.

    The commission figure is only ever what the affiliate dashboards report
    for that partner's subid. When nothing has been reported it stays null and
    the page says «لسه ما اتبلّغش» instead of showing a zero that would read as
    "you are owed nothing".
    """
    try:
        with open(PARTNERS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    try:
        with open(AFFILIATE_FILE, encoding="utf-8") as f:
            aff = json.load(f)
    except Exception:
        aff = {}
    partners = data.get("partners") or []
    key_hash = data.get("key_sha256") or ""
    updated = data.get("updated") or ""

    rows = []
    tot = {"visits": 0, "clicks": 0, "sales": 0, "value": 0.0,
           "commission": 0.0, "due": 0.0, "unreported": 0}
    for p in partners:
        visits = int(p.get("visits") or 0)
        clicks = int(p.get("clicks") or 0)
        sales = int(p.get("sales") or 0)
        value = float(p.get("sale_value") or 0)
        share = float(p.get("share_pct") or 0)
        raw_comm = p.get("commission_egp")
        reported = isinstance(raw_comm, (int, float))
        commission = float(raw_comm) if reported else 0.0
        due = commission * share / 100.0
        source = str(p.get("commission_source") or "")

        tot["visits"] += visits
        tot["clicks"] += clicks
        tot["sales"] += sales
        tot["value"] += value
        tot["commission"] += commission
        if reported:
            tot["due"] += due
        else:
            tot["unreported"] += 1

        if reported:
            comm_cell = f"{commission:,.0f}"
            due_cell = f"<b>{due:,.0f}</b>"
            working = (f"{value:,.0f} جنيه مبيعات ← {commission:,.0f} جنيه عمولتنا "
                       f"← {share:g}% للشريك = {due:,.0f} جنيه") if value else (
                       f"{commission:,.0f} جنيه عمولتنا ← {share:g}% للشريك = {due:,.0f} جنيه")
        else:
            comm_cell = '<span class="muted">لسه ما اتبلّغش</span>'
            due_cell = '<span class="muted">—</span>'
            working = "العمولة لسه ما وصلتش من داشبورد الأفلييت، فمفيش مبلغ مستحق محسوب."

        rows.append(
            "<tr><td><b>%s</b><br><code>%s</code>%s<br><span class=\"muted\">%s</span></td>"
            "<td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s%%</td><td>%s</td></tr>" % (
                html.escape(str(p.get("name") or "")), html.escape(str(p.get("slug") or "")),
                ("<br><span class=\"muted\">" + html.escape(source) + "</span>") if source else "",
                working,
                f"{visits:,}", f"{clicks:,}", f"{sales:,}",
                (f"{value:,.0f}" if value else "—"),
                comm_cell, (f"{share:g}" if share else "—"), due_cell))

    aff_rows = []
    for name, pl in sorted((aff.get("platforms") or {}).items()):
        aff_rows.append(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                html.escape(str(pl.get("name") or name)),
                f"{int(pl.get('sales_total') or 0):,}",
                f"{float(pl.get('commission_egp_total') or 0):,.0f}",
                "متصل" if pl.get("connected") else "غير متصل"))

    empty = "" if rows else (
        '<p class="muted">مفيش شركاء مسجّلين لحد دلوقتي. ضيف الشريك في '
        '<code>partners.json</code> بالحقول: slug, name, share_pct، وبعدها '
        'sale_value و commission_egp لما الداشبورد يبلّغ عنهم.</p>')

    table = ""
    if rows:
        table = (
            '<table><thead><tr><th>الشريك</th><th>زيارات</th><th>نقرات شراء</th>'
            '<th>عدد المبيعات</th><th>قيمة المبيعات (جنيه)</th><th>عمولة اشتري إمتى (جنيه)</th>'
            '<th>نصيب الشريك</th><th>مستحق للشريك (جنيه)</th></tr></thead>'
            '<tbody>' + "".join(rows) +
            '</tbody><tfoot><tr><th>الإجمالي</th><th>%s</th><th>%s</th><th>%s</th>'
            '<th>%s</th><th>%s</th><th></th><th>%s</th></tr></tfoot></table>' % (
                f'{tot["visits"]:,}', f'{tot["clicks"]:,}', f'{tot["sales"]:,}',
                f'{tot["value"]:,.0f}', f'{tot["commission"]:,.0f}', f'{tot["due"]:,.0f}'))
        if tot["unreported"]:
            table += ('<p class="muted">%d شريك لسه العمولة بتاعتهم ما وصلتش من الداشبورد، '
                      'فمش داخلين في إجمالي المستحق.</p>' % tot["unreported"])

    aff_table = ""
    if aff_rows:
        aff_table = (
            '<h2>أرقام المنصات (من داشبوردات الأفلييت)</h2>'
            '<table><thead><tr><th>المنصة</th><th>مبيعات</th><th>عمولة (جنيه)</th><th>الحالة</th></tr></thead>'
            '<tbody>' + "".join(aff_rows) + '</tbody></table>')

    return """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<script>
/* IN-APP BROWSER FIX (owner 2026-12-22): Facebook, Instagram, Messenger, TikTok and
   Line webviews block target="_blank" popups, so a store link tapped there did
   nothing. In those webviews open store links in the same tab instead. */
(function(){try{var ua=navigator.userAgent||"";if(!/FBAN|FBAV|FB_IAB|Instagram|Messenger|TikTok|Line\//i.test(ua))return;
document.addEventListener("click",function(e){var a=e.target&&e.target.closest?e.target.closest("a[href]"):null;if(!a)return;
var h=a.getAttribute("href")||"";if(!/^https?:/i.test(h))return;
if((a.getAttribute("target")||"")==="_blank"){e.preventDefault();window.location.href=h;}},true);}catch(err){}})();
</script>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow" />
<link rel="icon" href="/favicon.ico" sizes="48x48" />
<link rel="icon" type="image/png" sizes="96x96" href="/icon-96.png" />
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<title>الشركاء | اشتري إمتى</title>
<style>
body{font-family:"IBM Plex Sans Arabic",system-ui,sans-serif;background:#f4f6f9;color:#0a2540;margin:0;padding:24px}
.wrap{max-width:1000px;margin:0 auto}
h1{font-size:1.5rem;margin:0 0 4px}
h2{font-size:1.1rem;margin:26px 0 8px}
.muted{color:#54687c;font-size:.9rem}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden;font-size:.9rem}
th,td{padding:9px 10px;text-align:right;border-bottom:1px solid #d7dee8;vertical-align:top}
thead th{background:#e9edf3;font-weight:800}
tfoot th{background:#fdf3d7;font-weight:800}
code{background:#e9edf3;border-radius:6px;padding:1px 5px;font-size:.85rem;direction:ltr;display:inline-block}
a{color:#a8740a;font-weight:700}
.rule{background:#fff;border:1px solid #d7dee8;border-radius:12px;padding:12px 14px;margin:16px 0}
#gate{max-width:420px;margin:80px auto;text-align:center}
input{font:inherit;padding:9px 12px;border:1px solid #d7dee8;border-radius:10px;width:100%;box-sizing:border-box}
button{font:inherit;font-weight:800;margin-top:8px;padding:10px 16px;border:0;border-radius:10px;background:#e8a90c;color:#1a1206;cursor:pointer}
</style>
</head>
<body>
<div class="wrap">
<div id="gate" hidden>
  <h1>صفحة خاصة</h1>
  <p class="muted">دي صفحة شركاء اشتري إمتى. اكتب المفتاح اللي معاك.</p>
  <input id="k" type="password" placeholder="المفتاح" autocomplete="off" />
  <button id="go" type="button">افتح</button>
  <p class="muted" id="err"></p>
</div>
<div id="content" hidden>
<h1>شركاء اشتري إمتى</h1>
<p class="muted">آخر تحديث للأرقام: __UPDATED__</p>

<div class="rule">
<p><b>إزاي بنحسب نصيب الشريك:</b> النسبة دايمًا من <b>عمولة اشتري إمتى</b>، مش من سعر المنتج.
مثال: منتج بـ10,000 جنيه، عمولتنا 10% يعني 1,000 جنيه، وشريك على 2% ياخد 20 جنيه.</p>
<p class="muted">قيمة المبيعات ← عمولة اشتري إمتى (اللي الداشبورد بيقولها) ← نصيب الشريك = العمولة × النسبة.
العمولة مصدرها داشبوردات الأفلييت (نون وجوميا) عن طريق معرّف الشريك، ولو ما وصلتش بنكتب «لسه ما اتبلّغش» بدل ما نحسبها تقديري.</p>
</div>

__EMPTY__
__TABLE__
__AFF__

<h2>من فين تجيب الزيارات والنقرات</h2>
<p class="muted">في Google Analytics: Reports &gt; Engagement &gt; Events، دوّر على <code>ref_visit</code> و<code>ref_outbound</code>، واعمل breakdown على الـ parameter <code>ref</code> (لازم تسجّله Custom dimension الأول من Admin &gt; Custom definitions). صفحة <a href="https://analytics.google.com/" target="_blank" rel="noopener noreferrer">Google Analytics</a>.</p>
</div>
</div>
<script>
(function(){
  var HASH = "__KEY_HASH__";
  function show(){ document.getElementById("gate").hidden = true; document.getElementById("content").hidden = false; }
  function digest(s){
    if (!window.crypto || !crypto.subtle) return Promise.resolve("");
    var buf = new TextEncoder().encode(s);
    return crypto.subtle.digest("SHA-256", buf).then(function(h){
      return Array.prototype.map.call(new Uint8Array(h), function(b){ return ("0"+b.toString(16)).slice(-2); }).join("");
    });
  }
  function tryKey(k){
    if (!k) return Promise.resolve(false);
    return digest(k).then(function(h){ return h === HASH; });
  }
  var k = "";
  try { k = new URLSearchParams(location.search).get("k") || ""; } catch(e){}
  if (k){
    tryKey(k).then(function(ok){
      if (ok){ show(); return; }
      document.getElementById("gate").hidden = false;
      document.getElementById("err").textContent = "المفتاح مش مظبوط.";
    });
  } else {
    document.getElementById("gate").hidden = false;
    document.getElementById("go").onclick = function(){
      var v = document.getElementById("k").value;
      tryKey(v).then(function(ok){
        if (ok){ show(); } else { document.getElementById("err").textContent = "المفتاح مش مظبوط."; }
      });
    };
  }
})();
</script>
</body>
</html>
""".replace("__UPDATED__", html.escape(updated)) \
   .replace("__EMPTY__", empty) \
   .replace("__TABLE__", table) \
   .replace("__AFF__", aff_table) \
   .replace("__KEY_HASH__", key_hash)



# ---------------------------------------------------------------------------
# Partner-facing page (2026-12-19). One page, one key per partner. It shows a
# partner ONLY their own numbers: visits, buy clicks, how many sales were
# attributed to them, their share, and what is due. It never shows our
# commission or our commission rate, and it never shows the sale value: with
# value and amount due a partner could divide one by the other and recover the
# commission rate. Count of sales reveals nothing (owner decision 2026-12-19).
# ---------------------------------------------------------------------------
def build_partner_view():
    try:
        with open(PARTNERS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    rows = []
    for p in (data.get("partners") or []):
        h = p.get("key_sha256")
        if not h:
            continue
        share = float(p.get("share_pct") or 0)
        raw = p.get("commission_egp")
        reported = isinstance(raw, (int, float))
        due = (float(raw) * share / 100.0) if reported else None
        rows.append({
            "h": h,
            "name": str(p.get("name") or ""),
            "slug": str(p.get("slug") or ""),
            "visits": int(p.get("visits") or 0),
            "clicks": int(p.get("clicks") or 0),
            "sales": int(p.get("sales") or 0),
            "share": share,
            "due": (round(due, 2) if due is not None else None),
            "reported": reported,
        })
    payload = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")

    return """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<script>
/* IN-APP BROWSER FIX (owner 2026-12-22): Facebook, Instagram, Messenger, TikTok and
   Line webviews block target="_blank" popups, so a store link tapped there did
   nothing. In those webviews open store links in the same tab instead. */
(function(){try{var ua=navigator.userAgent||"";if(!/FBAN|FBAV|FB_IAB|Instagram|Messenger|TikTok|Line\//i.test(ua))return;
document.addEventListener("click",function(e){var a=e.target&&e.target.closest?e.target.closest("a[href]"):null;if(!a)return;
var h=a.getAttribute("href")||"";if(!/^https?:/i.test(h))return;
if((a.getAttribute("target")||"")==="_blank"){e.preventDefault();window.location.href=h;}},true);}catch(err){}})();
</script>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="robots" content="noindex, nofollow" />
<link rel="icon" href="/favicon.ico" sizes="48x48" />
<link rel="icon" type="image/png" sizes="32x32" href="/icon-32.png" />
<link rel="icon" type="image/png" sizes="96x96" href="/icon-96.png" />
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
<link rel="icon" type="image/svg+xml" href="/icon.svg" />
<link rel="manifest" href="/manifest.json" />
<meta name="theme-color" content="#0a2540" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<title>حساب الشريك | اشتري إمتى</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap" rel="stylesheet" />
<style>
:root{
  --bg:#f4f6f9; --surface:#ffffff; --surface-2:#e9edf3; --ink:#0a2540; --muted:#54687c;
  --line:#d7dee8; --navy:#0a2540; --gold:#e8a90c; --gold-strong:#a8740a; --gold-soft:#fdf3d7;
  --green:#0d7a4a; --shadow:0 10px 30px rgba(10,37,64,.10);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font-family:"IBM Plex Sans Arabic",system-ui,-apple-system,"Segoe UI",sans-serif;line-height:1.6}
.bar{background:var(--surface);border-bottom:1px solid var(--line)}
.bar .in{max-width:820px;margin:0 auto;padding:12px 18px;display:flex;align-items:center;gap:10px}
.mark{width:38px;height:38px;border-radius:11px;background:var(--navy);color:var(--gold);
  display:grid;place-items:center;font-family:"Cairo",sans-serif;font-weight:900;font-size:1.15rem}
.brand{font-family:"Cairo",sans-serif;font-weight:900;font-size:1.05rem;line-height:1.1}
.brand small{display:block;font-family:"IBM Plex Sans Arabic",sans-serif;font-weight:500;
  font-size:.72rem;color:var(--muted)}
main{max-width:820px;margin:0 auto;padding:18px 18px 40px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow)}
.hero{padding:22px 20px;margin-bottom:14px}
.eyebrow{margin:0 0 4px;color:var(--gold-strong);font-weight:800;font-size:.8rem;letter-spacing:.3px}
h1{font-family:"Cairo",sans-serif;font-size:1.5rem;margin:0 0 6px}
.hero p{margin:0 0 14px;color:var(--muted);font-size:.92rem}
.linkbox{display:flex;gap:8px;flex-wrap:wrap}
.linkbox input{flex:1 1 220px;min-width:0;font:inherit;font-size:.85rem;padding:11px 12px;
  border:1px solid var(--line);border-radius:11px;background:var(--surface-2);color:var(--ink);direction:ltr}
.linkbox button{font:inherit;font-weight:800;border:0;border-radius:11px;padding:11px 16px;
  background:var(--gold);color:#1a1206;cursor:pointer;white-space:nowrap}
.linkbox button:active{transform:translateY(1px)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:14px}
.stat{padding:16px 16px 14px}
.stat .k{display:block;color:var(--muted);font-size:.82rem;margin-bottom:6px}
.stat b{font-family:"Cairo",sans-serif;font-size:1.65rem;font-weight:900;line-height:1}
.due{background:var(--navy);color:#fff;border-radius:18px;padding:22px 20px;margin-bottom:14px;
  border:1px solid var(--navy)}
.due .k{display:block;color:#b9c7d8;font-size:.9rem;margin-bottom:6px}
.due b{font-family:"Cairo",sans-serif;font-weight:900;line-height:1;
  font-size:clamp(2.4rem,10vw,3.4rem);color:var(--gold);display:block}
.due .unit{font-family:"Cairo",sans-serif;font-size:1.1rem;font-weight:800;color:var(--gold);margin-inline-start:6px}
.due .note{display:block;margin-top:10px;color:#b9c7d8;font-size:.82rem}
.due.pending b{font-size:clamp(1.3rem,5vw,1.7rem);color:#fdf3d7}
.tips{padding:16px 18px;font-size:.86rem;color:var(--muted)}
.tips b{color:var(--ink)}
footer{color:var(--muted);font-size:.78rem;text-align:center;padding:8px 0 0}
#gate{max-width:420px;margin:60px auto;padding:22px;text-align:center}
#gate h1{font-size:1.25rem}
#gate p{color:var(--muted);font-size:.9rem}
#gate input{font:inherit;padding:11px 12px;border:1px solid var(--line);border-radius:11px;width:100%;margin-bottom:10px}
#gate button{font:inherit;font-weight:800;width:100%;padding:12px;border:0;border-radius:11px;
  background:var(--gold);color:#1a1206;cursor:pointer}
.err{color:#a8220a;font-size:.85rem;min-height:1.2em;margin:8px 0 0}
#gate .alt{background:none;color:var(--gold-strong);font-size:.88rem;padding:8px}
#gate .sep{display:flex;align-items:center;gap:10px;color:var(--muted);font-size:.8rem;margin:14px 0}
#gate .sep:before,#gate .sep:after{content:"";flex:1;border-top:1px solid var(--line)}
#gate button[disabled]{opacity:.55;cursor:wait}
.msg{font-size:.88rem;min-height:1.2em;margin:8px 0 0}
.msg.ok{color:var(--green)} .msg.bad{color:#a8220a}
@media (max-width:480px){
  h1{font-size:1.3rem}
  .hero{padding:18px 16px}
  .stat b{font-size:1.45rem}
}
</style>
</head>
<body>
<div class="bar"><div class="in">
  <span class="mark">٪</span>
  <span class="brand">اشتري إمتى<small>دليلك لأسعار مصر</small></span>
</div></div>

<div id="gate" hidden class="card">
  <h1>حساب الشريك</h1>
  <div id="loginbox">
    <p>ادخل بإيميلك والباسورد.</p>
    <input id="lemail" type="email" placeholder="الإيميل" autocomplete="email" dir="ltr" />
    <input id="lpass" type="password" placeholder="الباسورد" autocomplete="current-password" />
    <button id="login" type="button">ادخل</button>
    <button id="forgot" type="button" class="alt">نسيت الباسورد؟</button>
    <div class="sep">أو بالمفتاح</div>
    <input id="k" type="password" placeholder="المفتاح اللي وصلك من اشتري إمتى" autocomplete="off" />
    <button id="go" type="button">افتح الحساب بالمفتاح</button>
  </div>
  <div id="resetbox" hidden>
    <p>اكتب إيميلك وهنبعتلك كود من 6 أرقام تغيّر بيه الباسورد.</p>
    <input id="remail" type="email" placeholder="الإيميل" autocomplete="email" dir="ltr" />
    <button id="rsend" type="button">ابعت الكود</button>
    <div id="rstep2" hidden>
      <div class="sep">الكود اللي وصلك</div>
      <input id="rcode" type="text" inputmode="numeric" autocomplete="one-time-code" placeholder="الكود (6 أرقام)" dir="ltr" maxlength="6" />
      <input id="rpass" type="password" placeholder="الباسورد الجديد (8 حروف على الأقل)" autocomplete="new-password" />
      <button id="rconfirm" type="button">غيّر الباسورد</button>
    </div>
    <button id="rback" type="button" class="alt">رجوع للدخول</button>
  </div>
  <p class="msg" id="err"></p>
</div>

<main id="view" hidden>
  <section class="card hero">
    <p class="eyebrow">حساب الشريك</p>
    <h1 id="pname">أهلاً</h1>
    <p>ده لينكك اللي تشاركه. أي حد يفتح اشتري إمتى منه بيتحسب ليك — انسخه وابعته للمتابعين.</p>
    <div class="linkbox">
      <input id="mylink" readonly dir="ltr" />
      <button id="copy" type="button">انسخ اللينك</button>
    </div>
  </section>

  <section class="stats">
    <div class="card stat"><span class="k">زيارات من لينكك</span><b id="v">0</b></div>
    <div class="card stat"><span class="k">نقرات على زرار الشراء</span><b id="c">0</b></div>
    <div class="card stat"><span class="k">مبيعات منسوبة لك</span><b id="s">0</b></div>
    <div class="card stat"><span class="k">نصيبك</span><b id="sh">—</b></div>
  </section>

  <section class="due" id="duecard">
    <span class="k">مستحق لك</span>
    <b id="d">—</b>
    <span class="note" id="dnote">بيتحسب من عمولة الموقع اللي المتجر بيأكدها، بنسبة نصيبك.</span>
  </section>

  <section class="card tips">
    <b>ملاحظات سريعة:</b> المبيعات بتتأكد من المتجر بعد الشراء، فممكن تتأخر يوم أو أكتر.
    لينكك بيفضل شغال على طول، والزيارات بتتحسب من أول ما حد يفتح الموقع من اللينك.
  </section>
  <footer>اشتري إمتى — صفحة خاصة بالشريك</footer>
</main>

<script>
(function(){
  var ROWS = __PAYLOAD__;
  function digest(s){
    if (!window.crypto || !crypto.subtle) return Promise.resolve("");
    return crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)).then(function(h){
      return Array.prototype.map.call(new Uint8Array(h), function(b){ return ("0"+b.toString(16)).slice(-2); }).join("");
    });
  }
  function money(n){ return Math.round(n).toLocaleString("en-US"); }
  function show(row, key){
    document.getElementById("gate").hidden = true;
    document.getElementById("view").hidden = false;
    if (row.name) document.getElementById("pname").textContent = "أهلاً " + row.name;
    document.getElementById("v").textContent = row.visits.toLocaleString("en-US");
    document.getElementById("c").textContent = row.clicks.toLocaleString("en-US");
    document.getElementById("s").textContent = row.sales.toLocaleString("en-US");
    document.getElementById("sh").textContent = row.share ? (row.share + "%") : "—";
    /* The link a partner shares is the referral link (?ref=slug), which
       ref-partner.js reads. The dashboard link they are already on is never
       printed anywhere: sharing it would send their followers to their own
       earnings page and count nothing. */
    var link = location.origin + "/?ref=" + encodeURIComponent(row.slug || "");
    document.getElementById("mylink").value = link;
    if (row.reported){
      document.getElementById("d").innerHTML = money(row.due) + '<span class="unit">جنيه</span>';
    } else {
      document.getElementById("duecard").className = "due pending";
      document.getElementById("d").textContent = "لسه ما اتبلّغش";
      document.getElementById("dnote").textContent = "أول ما المتجر يأكد المبيعات، المبلغ هيظهر هنا.";
    }
    var btn = document.getElementById("copy");
    btn.onclick = function(){
      var val = document.getElementById("mylink").value;
      var done = function(){ btn.textContent = "✓ اتنسخ"; setTimeout(function(){ btn.textContent = "انسخ اللينك"; }, 1800); };
      if (navigator.clipboard && navigator.clipboard.writeText){
        navigator.clipboard.writeText(val).then(done).catch(function(){ fallback(); });
      } else { fallback(); }
      function fallback(){
        var el = document.getElementById("mylink");
        el.removeAttribute("readonly"); el.select();
        try { document.execCommand("copy"); done(); } catch(e){ el.setAttribute("readonly", ""); }
        el.setAttribute("readonly", "");
      }
    };
  }
  function open_(k){
    if (!k) return Promise.resolve(false);
    return digest(k).then(function(h){
      for (var i = 0; i < ROWS.length; i++){
        if (ROWS[i].h === h){ show(ROWS[i], k); return true; }
      }
      return false;
    });
  }
  /* ---- email login + password reset (worker /partner/*) ---- */
  var API = "https://ishtryemta-live.ishtryemta.workers.dev";
  var SEND_FAIL = "مش قادرين نبعت الإيميل دلوقتي، جرّب تاني";
  function msg(t, ok){
    var el = document.getElementById("err");
    el.textContent = t || "";
    el.className = "msg " + (ok ? "ok" : "bad");
  }
  function api(path, body, failText){
    var ctrl = ("AbortController" in window) ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function(){ ctrl.abort(); }, 15000) : null;
    return fetch(API + path, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function(r){
      if (timer) clearTimeout(timer);
      return r.json().catch(function(){ return {}; }).then(function(j){
        return {status: r.status, body: j};
      });
    }).catch(function(){
      if (timer) clearTimeout(timer);
      return {status: 0, body: {message: failText}};
    });
  }
  function busy(btn, on, label){
    btn.disabled = on;
    if (label) btn.textContent = label;
  }
  document.getElementById("forgot").onclick = function(){
    document.getElementById("loginbox").hidden = true;
    document.getElementById("resetbox").hidden = false;
    msg("");
  };
  document.getElementById("rback").onclick = function(){
    document.getElementById("resetbox").hidden = true;
    document.getElementById("loginbox").hidden = false;
    msg("");
  };
  document.getElementById("rsend").onclick = function(){
    var btn = this;
    var email = document.getElementById("remail").value.trim();
    if (!email){ msg("اكتب إيميلك الأول."); return; }
    busy(btn, true, "بنبعت…");
    api("/partner/password-reset/request", {email: email}, SEND_FAIL).then(function(r){
      busy(btn, false, "ابعت الكود تاني");
      if (r.status === 200){
        document.getElementById("rstep2").hidden = false;
        msg(r.body.message || "لو الإيميل مسجل عندنا، هيوصلك كود على الإيميل خلال دقايق.", true);
      } else {
        /* Send failure is always visible, never a fake success. */
        msg(r.body.message || SEND_FAIL);
      }
    });
  };
  document.getElementById("rconfirm").onclick = function(){
    var btn = this;
    var email = document.getElementById("remail").value.trim();
    var code = document.getElementById("rcode").value.trim();
    var pass = document.getElementById("rpass").value;
    if (!/^\d{6}$/.test(code)){ msg("الكود 6 أرقام."); return; }
    if (pass.length < 8){ msg("الباسورد الجديد لازم يكون 8 حروف على الأقل."); return; }
    busy(btn, true, "بنغيّر…");
    api("/partner/password-reset/confirm", {email: email, code: code, new_password: pass}, "مش قادرين نكمل دلوقتي، جرّب تاني").then(function(r){
      busy(btn, false, "غيّر الباسورد");
      if (r.status === 200){
        document.getElementById("resetbox").hidden = true;
        document.getElementById("loginbox").hidden = false;
        document.getElementById("lemail").value = email;
        msg(r.body.message || "الباسورد اتغير. ادخل بالباسورد الجديد.", true);
      } else {
        msg(r.body.message || "الكود مش مظبوط أو انتهت صلاحيته.");
      }
    });
  };
  document.getElementById("login").onclick = function(){
    var btn = this;
    var email = document.getElementById("lemail").value.trim();
    var pass = document.getElementById("lpass").value;
    if (!email || !pass){ msg("اكتب الإيميل والباسورد."); return; }
    busy(btn, true, "بندخل…");
    api("/partner/login", {email: email, password: pass}, "مش قادرين نكمل دلوقتي، جرّب تاني").then(function(r){
      busy(btn, false, "ادخل");
      if (r.status === 200 && r.body.token){
        try { sessionStorage.setItem("partner_token", r.body.token); } catch(e){}
        for (var i = 0; i < ROWS.length; i++){
          if (r.body.slug && ROWS[i].slug === r.body.slug){ show(ROWS[i], ""); return; }
        }
        msg("دخلت بنجاح" + (r.body.name ? "، أهلاً " + r.body.name : "") + ".", true);
      } else {
        msg(r.body.message || "الإيميل أو الباسورد مش مظبوط.");
      }
    });
  };
  var k = "";
  try { k = new URLSearchParams(location.search).get("k") || ""; } catch(e){}
  if (k){
    open_(k).then(function(ok){
      if (!ok){ document.getElementById("gate").hidden = false; document.getElementById("err").textContent = "المفتاح مش مظبوط."; }
    });
  } else {
    document.getElementById("gate").hidden = false;
    document.getElementById("go").onclick = function(){
      open_(document.getElementById("k").value).then(function(ok){
        if (!ok) document.getElementById("err").textContent = "المفتاح مش مظبوط.";
      });
    };
  }
})();
</script>
</body>
</html>
""".replace("__PAYLOAD__", payload)


def category_stats(products):
    """Per category: how many products, and the cheapest price we can confirm."""
    counts, lowest = {}, {}
    for p in products:
        cid = p.get("category")
        counts[cid] = counts.get(cid, 0) + 1
        low = lowest_fresh(p)
        if low is not None and (cid not in lowest or low < lowest[cid]):
            lowest[cid] = low
    return counts, lowest


def category_links_html(data, products):
    """Homepage paths into the category pages (internal linking, 2026-12-19).

    Pills under the search box are the visible way in; the cards under the grid
    are the full map. Both carry the real count and the cheapest confirmed
    price, so the link says what waits on the other side instead of just a word.
    A category with nothing pageable is left out: a link into an empty page
    costs a visitor the one click the site could not afford.
    """
    counts, lowest = category_stats(products)
    cats = [c for c in sorted(data["categories"],
                              key=lambda x: (-counts.get(x["id"], 0), x.get("sort", 0)))
            if counts.get(c["id"])]
    pills = "".join(
        f'<a href="category/{c["id"]}.html">{html.escape(c["label"])}'
        + (f'<b>من {fmt_price(lowest[c["id"]])}</b>' if c["id"] in lowest
           else f'<b>{counts[c["id"]]}</b>')
        + '</a>' for c in cats)
    return pills


def fill_404_links(data, products):
    """Keep the 404 page a real hub, because that is where old links land.

    GA4 shows a large share of page views arriving at a path that no longer
    exists, and that visitor only ever sees 404.html. Six hand-written category
    names drift away from products.json the moment a category is renamed; this
    writes every category with its live count and cheapest confirmed price
    between the markers the page carries, so the page cannot go stale.
    """
    path = os.path.join(HERE, "404.html")
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        page = f.read()
    start, end = "<!-- CATLINKS:START", "<!-- CATLINKS:END -->"
    i, j = page.find(start), page.find(end)
    if i < 0 or j < 0 or j < i:
        print("WARNING: 404.html has no CATLINKS markers - its links were left alone")
        return 0
    counts, lowest = category_stats(products)
    cats = [c for c in sorted(data["categories"],
                              key=lambda x: (-counts.get(x["id"], 0), x.get("sort", 0)))
            if counts.get(c["id"])]
    links = "".join(
        f'<a href="/category/{c["id"]}.html">{html.escape(c["label"])}'
        + (f' <span class="n">{counts[c["id"]]} · من {fmt_price(lowest[c["id"]])} جنيه</span>'
           if c["id"] in lowest else f' <span class="n">{counts[c["id"]]}</span>')
        + '</a>' for c in cats)
    cend = page.find("-->", i) + 3
    page = page[:cend] + "\n  " + links + "\n  " + page[j:]
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return len(cats)


def check_old_prefix_redirect():
    """Guard the 404 redirect: it may only ever fire on the old project prefix.

    A redirect that fires on a path that exists is a soft-404 trap - the page is
    served, the visitor and the crawler are bounced somewhere else, and nobody
    notices until rankings move. This checks the rule against paths that must
    match and paths that must not, and then asks the live site whether the real
    paths still answer 200. A build that cannot reach the network says so and
    keeps going; a build that gets a wrong answer fails.
    """
    path = os.path.join(HERE, "404.html")
    if not os.path.exists(path):
        return ["404.html is missing, so old paths fall through with no redirect"]
    with open(path, encoding="utf-8") as f:
        page = f.read()
    problems = []
    if 'location.replace(target)' not in page:
        problems.append("404.html no longer carries the old-prefix redirect script")
    # Read the rule out of the page itself. Checking a copy of the pattern in
    # this file would pass while the shipped regex was the broken one.
    m = re.search(r"location\.pathname\.match\(/(.*)/([a-z]*)\)", page)
    rx = None
    if not m:
        problems.append("cannot find the redirect rule inside 404.html")
    else:
        pat_src, flags = m.group(1).replace("\\/", "/"), m.group(2)
        try:
            rx = re.compile(pat_src, re.I if "i" in flags else 0)
        except re.error as exc:
            problems.append(f"the redirect rule in 404.html does not compile: {exc}")
    must_match = ["/ishtryemta", "/ishtryemta/", "/ishtryemta/index.html",
                  "/ishtryemta/category/phones.html", "/ISHTRYEMTA/"]
    must_not = ["/", "/index.html", "/about.html", "/category/phones.html",
                "/products/galaxy-a35.html", "/ishtryemta-foo.html",
                "/ishtryemtaapp", "/robots.txt", "/sitemap.xml"]
    if rx is not None:
        for q in must_match:
            if not rx.match(q):
                problems.append(f"the redirect would not fire on the old path {q}")
        for q in must_not:
            if rx.match(q):
                problems.append(f"the redirect would fire on a live path {q}")
    import urllib.request
    for p in ("/", "/category/phones.html", "/products/galaxy-a35.html"):
        try:
            req = urllib.request.Request(SITE.rstrip("/") + p, method="HEAD",
                                         headers={"User-Agent": "IshtryemtaBot/1.0"})
            with urllib.request.urlopen(req, timeout=4) as r:
                if r.status != 200:
                    problems.append(f"live check: {p} answered {r.status}, expected 200")
        except Exception as exc:
            print(f"WARNING: live redirect check skipped ({exc})")
            break
    return problems



# ---- no free exits (owner rule 2026-12-21) --------------------------------
# "There will never be a buy button on the site that sends a customer somewhere
# without our affiliate link, under any circumstance." A rule that lives in a
# memory drifts back within a month, so it lives here: every anchor this build
# writes is scanned before anything is published, and an untracked exit to a
# store fails the build. Prices from stores we do not track stay on the page as
# plain text - information, not an exit.
STORE_HOSTS = ("jumia.com.eg", "noon.com", "amazon.eg", "raneen.com",
               "sharafdg.com", "carrefouregypt.com", "aliexpress.com",
               "stylewe.com", "justfashionnow.com", "noracora.com",
               "aliyun", "jmia.io", "codeaven.com", "rzekl.com", "qwpeg.com")
TRACKED_MARKERS = ("jmia.io/", "utm_medium=AFF5ba6fa48ec76", "tag=ishtryemta-21",
                   "codeaven.com/g/", "rzekl.com/g/", "qwpeg.com/g/")


def untracked_store_links(text):
    """Every href in `text` that points at a store without our tracking."""
    bad = []
    for m in re.finditer(r'href="([^"]+)"', text):
        href = m.group(1).replace("&amp;", "&")
        if not href.startswith("http"):
            continue
        host = href.split("//", 1)[-1].split("/", 1)[0].lower()
        if not any(h in host for h in STORE_HOSTS):
            continue
        if any(mk in href for mk in TRACKED_MARKERS):
            continue
        bad.append(href[:120])
    return bad


def unpaid_store_name_links(text):
    """Anchors whose text is the name of a store that pays us nothing in Egypt.

    Noon's programme is UAE/KSA only, so a noon click earns zero: its name must
    be plain text wherever it appears, and only its price stays on the page."""
    labels = {STORE_LABELS.get(s, s) for s in NO_PAY_EGYPT}
    bad = []
    for m in re.finditer(r"<a\s[^>]*>(.*?)</a>", text, re.S):
        label = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        if label in labels:
            bad.append(m.group(0)[:120])
    return bad


def assert_no_untracked_store_links(pages):
    """pages: iterable of (name, html). Fails the build on the first page that
    sends a shopper to a store for free."""
    problems = []
    for name, text in pages:
        bad = untracked_store_links(text)
        if bad:
            problems.append((name, bad[:3]))
        unpaid = unpaid_store_name_links(text)
        if unpaid:
            problems.append((name, ["store-name link to a non-paying store: " + u for u in unpaid[:3]]))
    if problems:
        for name, bad in problems[:10]:
            for href in bad:
                print(f"ERROR: untracked store link on {name}: {href}", file=sys.stderr)
        raise SystemExit(f"FATAL: {len(problems)} page(s) send a shopper to a store without our affiliate link")

def main():
    with open(DATA, encoding="utf-8") as f:
        data = json.load(f)
    products = data["products"]
    # USER RULE 2026-12-05: a product with no tracked buy link never shows
    # to customers. It stays in products.json (pending) and appears
    # automatically once its link is ready and the site rebuilds.
    visible = [p for p in products if pageable(p)]
    hidden_ids = sorted(p["id"] for p in products if p not in visible)
    products = visible
    # Owner order 2026-12-19: Amazon sits on EVERY product page, as a link
    # only (direct ASIN link where the data has one, tagged search link
    # otherwise). Nothing price-derived ever reads these rows.
    amazon_direct, amazon_search = add_amazon_rows(products)
    print(f"amazon rows: {amazon_direct} direct ASIN links, {amazon_search} tagged search links")
    cats, counts = js_cats({"products": products, "categories": data["categories"]})
    history = load_history()

    # ---- Index policy (owner-approved 2026-12-20) ---------------------------
    # Two days on the new domain: 990 URLs known to Google, 37 indexed, 0
    # impressions. The first cut indexed only the pages that showed a
    # comparison or a price drop; the owner widened it the same night to every
    # page that shows a live price (see _substantial). What stays out is a page
    # with nothing to buy, and the colour variants of a model, which are the
    # same page to Google: each colour group keeps one canonical page and the
    # rest point their canonical at it. Nothing is deleted: every URL still
    # answers for a shopper, and the rule is recomputed on every build.
    variant_groups = {}
    for p in products:
        variant_groups.setdefault(variant_key(p), []).append(p)

    def _variant_rank(q):
        low = lowest_fresh(q)
        return (-len(shown_rows(q)), low if low is not None else 10 ** 12, q["id"])

    canonical_id = {}
    for group in variant_groups.values():
        best = sorted(group, key=_variant_rank)[0]
        for q in group:
            canonical_id[q["id"]] = best["id"]

    def _substantial(p):
        # OWNER DECISION 2026-12-21, the morning after the first cut: every
        # product page that shows a live price is in the index, whatever its
        # category and however many stores it has. One rule, no category
        # exceptions: a page with a price you can act on belongs in the index;
        # a page with nothing to buy does not, and the colour duplicates point
        # at the page they duplicate.
        return bool(shown_rows(p))

    indexable = {p["id"] for p in products
                 if canonical_id[p["id"]] == p["id"] and _substantial(p)}
    print(f"index policy: {len(indexable)} product pages indexable, "
          f"{len(products) - len(indexable)} noindex, "
          f"{sum(1 for a, b in canonical_id.items() if a != b)} colour variants merged")
    updated = data["meta"]["updated"]
    updated_ar = ar_date(updated)
    ga4_id = load_ga4_id()
    ga4 = ga4_snippet(ga4_id) + cfwa_snippet(load_cfwa_token())
    adsense = adsense_snippet(load_adsense_id())
    ad_slots = load_adsense_slots()
    ad_top = ad_unit(load_adsense_id(), ad_slots.get("adsense_slot_product_top", ""),
                     "فوق، بعد جدول الأسعار")
    ad_bottom = ad_unit(load_adsense_id(), ad_slots.get("adsense_slot_product_bottom", ""),
                        "تحت، بعد المنتجات المشابهة")
    # Site-wide placements (2026-12-20): the homepage/search grid and the
    # category lists carry most of the traffic, so they get one unit each, in
    # the flow where the visitor is reading - not stacked, not on top.
    ad_home = ad_unit(load_adsense_id(), ad_slots.get("adsense_slot_home", ""),
                      "وسط شبكة المنتجات، بعد الكارت التامن", wrap_id="adHome")
    ad_cat = ad_unit(load_adsense_id(), ad_slots.get("adsense_slot_category", ""),
                     "وسط قايمة التصنيف، بعد 10 منتجات")

    # Header widget for the non-homepage page types (see HEADER_JS). Both sit
    # one directory deep, so the service worker and product links are "../".
    def header_js(page_product):
        return (HEADER_JS
                .replace("__VAPID_PUBLIC_KEY__", VAPID_PUBLIC_KEY)
                .replace("__SW_PATH__", "../sw.js")
                .replace("__PRODUCT_HREF_PREFIX__", "../products/")
                .replace("__PAGE_PRODUCT__",
                         "null" if page_product is None else
                         json.dumps(page_product, ensure_ascii=False).replace("</", "<\\/")))

    # AUTO-SEO GUARD: fail loudly on missing title/description/price/URL.
    errors, warnings = validate(data)
    for w in warnings:
        print(f"WARNING: {w}")
    if errors:
        print("SEO VALIDATION FAILED — build aborted, no files written:")
        for e in errors:
            print(f"  ERROR: {e}")
        sys.exit(1)

    # Amazon is listed as a retailer but its price is never shown or compared
    # here, so the price-comparison claim names only the priced stores.
    stores_txt = "جوميا ونون ورنين"
    desc = (f"اشتري إمتى (اشتري امتى): قارن أسعار كل حاجة في مصر بين {stores_txt} — موبايلات، أجهزة كهربائية، "
            "ملابس، أحذية، ساعات، تجميل، عطور، لابتوبات — واعرف أرخص سعر قبل ما تدفع، "
            "وحكم صريح: اشتري دلوقتي ولا استنى.")
    kw_parts = ["اشتري إمتى", "اشتري امتى", "موقع اشتري امتى",
                "مقارنة أسعار", "أرخص سعر في مصر"]
    for c in sorted(data["categories"], key=lambda x: x["sort"]):
        if counts.get(c["id"]):
            kw_parts.append("أسعار " + c["label"] + " في مصر")
    for p in products[:8]:
        kw_parts.append("سعر " + p["name"].split("—")[0].strip())
    keywords = ", ".join(kw_parts)

    # Static links to the category pages: the store grid below is rendered by
    # JS, so without these the homepage hands Googlebot no crawl path down to
    # the product pages.
    cat_nav = " ".join(f'<a href="category/{c["id"]}.html">{html.escape(c["label"])}</a>'
                       for c in cats if c["id"] != "all")
    cat_pills = category_links_html(data, products)

    # Homepage catalogue as its own file (2026-12-19 speed work). It used to be
    # inlined into index.html, which made one document carry all 845 products:
    # 1.25 MB of JSON that every phone had to download and parse before the page
    # could paint. The homepage now fetches it after first paint.
    payload = js_products(products, history)
    with open(OUT_DATA, "w", encoding="utf-8") as f:
        f.write("/* Generated by build.py from products.json. The homepage fetches this "
                "after the page is up; never edit by hand. */\n")
        f.write("window.PDATA=")
        f.write(json.dumps({"products": payload}, ensure_ascii=False))
        f.write(";\n")

    js = (JS.replace("__FIRST_JSON__", json.dumps(home_lead(payload), ensure_ascii=False))
            .replace("__TOTAL__", str(len(payload)))
            .replace("__CATS_JSON__", json.dumps(cats, ensure_ascii=False))
            .replace("__SEARCH_GROUPS__", json.dumps(search_groups(), ensure_ascii=False))
            .replace("__VAPID_PUBLIC_KEY__", VAPID_PUBLIC_KEY))

    # The first card is the first thing a shopper sees: preload its image and
    # warm its host so the largest paint is not stuck behind the data file.
    lcp_preload = ""
    if products and products[0].get("image"):
        from urllib.parse import urlsplit
        img0 = products[0]["image"]
        origin0 = urlsplit(img0).scheme + "://" + urlsplit(img0).netloc
        lcp_preload = ('<link rel="preconnect" href="%s" crossorigin />\n'
                       '<link rel="preload" as="image" href="%s" />'
                       % (html.escape(origin0, quote=True), html.escape(img0, quote=True)))

    html_out = (HTML_TEMPLATE
                .replace("__DESC__", html.escape(desc, quote=True))
                .replace("__KEYWORDS__", html.escape(keywords, quote=True))
                .replace("__CAT_NAV__", cat_nav)
                .replace("__CAT_PILLS__", cat_pills)
                .replace("__AD_HOME__", ad_home)
                .replace("__AD_PUSH__", AD_PUSH)
                .replace("__SITE__", SITE)
                .replace("__AMAZON_NOTE__", AMAZON_NOTE)
                .replace("__JSONLD__", json.dumps(json_ld(products), ensure_ascii=False, indent=2))
                .replace("__SITEJSONLD__", json.dumps(site_ld(), ensure_ascii=False, indent=2))
                .replace("__GA4__", ga4)
                .replace("__ADSENSE__", adsense)
                .replace("__CSS__", CSS)
                .replace("__PRELOAD__", lcp_preload)
                .replace("__UPDATED_AR__", updated_ar)
                .replace("__JS__", js))
    with open(OUT_HTML, "w", encoding="utf-8") as f:
        f.write(html_out)

    # ---- Service worker (sw.js) at the site root — push notifications.
    with open(OUT_SW, "w", encoding="utf-8") as f:
        f.write(SW_TEMPLATE.replace("__SITE__", SITE))

    # ---- Per-product pages: unique SEO title/description + Product JSON-LD each.
    # Internal linking: card -> product page; product page -> category (?cat=) + related.
    cat_label = {c["id"]: c["label"] for c in data["categories"]}
    by_cat = {}
    for p in products:
        by_cat.setdefault(p["category"], []).append(p)
    # ---- Programmatic long-tail pages (2026-12-21): planned here so the
    # product and category pages rendered below can link into the new tree,
    # written just before the sitemap so it can list every new URL.
    import seo_pages
    seo_pl = seo_pages.plan(products, history, cat_label, updated)
    print(f"json-ld brand: {sum(1 for p in products if product_brand(p['name'], p['id']))} "
          f"of {len(products)} products name a brand; the rest carry none")
    print(f"seo plan: {len(seo_pl['families'])} model pages, "
          f"{len(seo_pl['compares'])} comparisons, {len(seo_pl['brands'])} brands, "
          f"{len(seo_pl['cats'])} cheapest pages, {len(seo_pl['drops'])} price drops")
    os.makedirs(PRODUCTS_DIR, exist_ok=True)
    # Remove stale generated pages (only files build.py owns in products/).
    for fn in os.listdir(PRODUCTS_DIR):
        if fn.endswith(".html") and fn[:-5] not in {p["id"] for p in products}:
            os.remove(os.path.join(PRODUCTS_DIR, fn))
    # DUPLICATE-TITLE GUARD (2026-12-19): two near-identical listings - the same
    # speaker in another colour, a cleanser in another size - can land on the
    # same 60-character title once the variant tail no longer fits, and Google
    # treats duplicate titles as one page. Only the pages that actually collide
    # are touched: each keeps «سعر <المنتج> في مصر» and gets the detail that
    # separates it, instead of the price tail it shared with its twin. A rebuild
    # never rewrites the title of a page that was already unique.
    def _low_and_label(p):
        low = lowest_fresh(p)
        label = ""
        if low is not None:
            lr = next((r for r in p["retailers"]
                       if not r.get("stale") and not r.get("unavailable")
                       and r.get("in_stock", True)
                       and not r.get("broken") and is_tracked(r)
                       and r["price"] == low), None)
            if lr is not None:
                label = STORE_LABELS.get(lr["store"], lr["store"])
        return low, label

    seo_titles = {}
    for p in products:
        low0, label0 = _low_and_label(p)
        seo_titles[p["id"]] = product_seo_title(p, low0, label0)

    def _compose(short, extra, suffix):
        core = f"سعر {short} في مصر — {extra}"
        if len(core) + len(suffix) <= 68:
            return core + suffix
        nm = short
        while len(nm) > 10 and len(f"سعر {nm} في مصر — {extra}") > 68:
            nm = nm.rsplit(" ", 1)[0] if " " in nm else nm[:-1]
        core = f"سعر {nm} في مصر — {extra}"
        return core + suffix if len(core) + len(suffix) <= 72 else core

    by_title = {}
    for p in products:
        by_title.setdefault(seo_titles[p["id"]], []).append(p)
    colliding = [g for g in by_title.values() if len(g) > 1]
    taken = {t for t, g in by_title.items() if len(g) == 1}
    for group in colliding:
        for p in group:
            short = short_name(p)
            short_toks = set(short.split())
            nm = p.get("name") or ""
            cands = []
            if "—" in nm:
                cands.append(nm.split("—")[-1].strip())
            for g in reversed(re.findall(r"\(([^)]+)\)", nm)):
                cands.append(g.strip())
            if p.get("spec"):
                cands.extend(c.strip() for c in p["spec"].split("•"))
            low0, _ = _low_and_label(p)
            if low0 is not None:
                cands.append(f"{low0:,} جنيه")
            new = None
            for c in cands:
                if not c or c in taken:
                    continue
                # a candidate that only repeats words already in the name
                # separates nothing: «جهاز بلايستيشن 5 سليم» on a page whose
                # name is «بلايستيشن 5 سليم …» is the same title twice.
                toks = set(c.split())
                if toks and toks <= short_toks:
                    continue
                # a model-code fragment («(49)», «GR-RT559WE-DMN») tells a
                # shopper nothing, so only Arabic detail may separate a title.
                if len(c) < 3 or not re.search(r"[\u0600-\u06FF]", c):
                    continue
                trial = _compose(short, c, BRAND_SUFFIX)
                if trial in taken or trial in seo_titles.values():
                    continue
                new = trial
                break
            if new is None:
                i = 2
                while (_compose(short, f"نسخة {i}", BRAND_SUFFIX) in taken
                       or _compose(short, f"نسخة {i}", BRAND_SUFFIX) in seo_titles.values()):
                    i += 1
                new = _compose(short, f"نسخة {i}", BRAND_SUFFIX)
            seo_titles[p["id"]] = new
            taken.add(new)
    if len(set(seo_titles.values())) != len(seo_titles):
        raise SystemExit("FATAL: product titles still collide after the de-dup pass")

    for p in products:
        low = lowest_fresh(p)
        low_store_label = ""
        low_buy = None
        if low is not None:
            lr = next((r for r in p["retailers"]
                       if not r.get("stale") and not r.get("unavailable")
                       and r.get("in_stock", True)
                       and not r.get("broken") and is_tracked(r)
                       and r["price"] == low), None)
            if lr is not None:
                low_store_label = STORE_LABELS.get(lr["store"], lr["store"])
                low_buy = buy_url(lr)
        title = seo_titles[p["id"]]
        pdesc = product_seo_desc(p, low, low_store_label)
        # Index policy: a colour variant of an indexed model points its
        # canonical at that model's page, so Google reads the group as one
        # page. A page outside the index keeps its own canonical and says
        # noindex, follow: shoppers still land on it, and the links it carries
        # still count.
        canon_id = canonical_id.get(p["id"], p["id"])
        if canon_id in indexable:
            canonical = SITE + f"products/{canon_id}.html"
            robots = "index, follow"
        else:
            canonical = SITE + f"products/{p['id']}.html"
            robots = "noindex, follow"
        cat_url = SITE + f"category/{p['category']}.html"
        # Product JSON-LD (SEO 2026-12-17): sku/url/brand + one Offer per
        # verified store, so Google can show the comparison instead of one
        # anonymous price. Only tracked, fresh, in-stock rows — the same rows
        # a customer may buy through. Never an unverified price.
        ld_product = {"@context": "https://schema.org", "@type": "Product",
                      "name": ld_name(p["name"]), "description": p.get("spec", ""),
                      "sku": sku_of(p["id"]), "url": canonical}
        brand = product_brand(p["name"], p["id"])
        if brand:
            ld_product["brand"] = {"@type": "Brand", "name": brand}
        if p.get("image"):
            ld_product["image"] = p["image"]
        ld_offers = []
        # Every price the page shows, so the markup's lowest offer equals the
        # page's lowest price. A row with no tracked buy exit (noon is
        # price-reference only; an untracked Jumia row has no minted link yet)
        # carries this page's canonical URL, never the store's own URL: the
        # structured data must not become a free exit the visible page forbids.
        for r in sorted(shown_rows(p), key=lambda x: x["price"]):
            offer = {
                "@type": "Offer",
                "priceCurrency": "EGP",
                # Google types price as a Number and its merchant listing check
                # rejects a quoted string (2026-12-19: 776 items read as invalid
                # merchant listings while the product snippet passed).
                "price": (int(norm_price(r["price"]))
                          if float(norm_price(r["price"])).is_integer()
                          else float(norm_price(r["price"]))),
                "itemCondition": ("https://schema.org/RefurbishedCondition"
                                  if p.get("condition") == "refurbished"
                                  else "https://schema.org/NewCondition"),
                "availability": "https://schema.org/InStock",
                "url": buy_url(r) or canonical,
                "seller": {"@type": "Organization",
                           "name": STORE_LABELS.get(r["store"], r["store"])},
            }
            # USER RULE 2026-12-17 16:10: only what the data actually states.
            # free_shipping_egypt=true is the one shipping fact products.json
            # carries, so it becomes a 0 EGP shippingRate for that offer.
            # Nothing is claimed where the flag is absent, and no return
            # policy, condition or GTIN is invented.
            if r.get("free_shipping_egypt"):
                offer["shippingDetails"] = {
                    "@type": "OfferShippingDetails",
                    "shippingRate": {"@type": "MonetaryAmount",
                                     "value": 0, "currency": "EGP"},
                    "shippingDestination": {"@type": "DefinedRegion",
                                            "addressCountry": "EG"},
                }
            ld_offers.append(offer)
        if p.get("condition") == "refurbished":
            ld_product["itemCondition"] = "https://schema.org/RefurbishedCondition"
        if ld_offers:
            # A list of Offer, never an AggregateOffer: Google's merchant listing
            # requires an Offer because the merchant has to be the seller, and it
            # accepts AggregateOffer only for product snippets. Every store keeps
            # its own price here, so nothing is dropped to satisfy the validator.
            if len(ld_offers) == 1:
                ld_product["offers"] = ld_offers[0]
            else:
                # Product snippets read the price range from an
                # AggregateOffer (Search Console flagged the missing
                # "highPrice" 2026-12-22); merchant listings keep the
                # per-store Offer entries above. Both carry only prices
                # the page itself shows.
                prices = [o["price"] for o in ld_offers]
                ld_product["offers"] = ld_offers + [{
                    "@type": "AggregateOffer",
                    "priceCurrency": "EGP",
                    "lowPrice": min(prices),
                    "highPrice": max(prices),
                    "offerCount": len(ld_offers),
                    "availability": "https://schema.org/InStock",
                    "url": canonical,
                }]
        ld_crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                    "itemListElement": [
                        {"@type": "ListItem", "position": 1, "name": "الرئيسية",
                         "item": SITE},
                        {"@type": "ListItem", "position": 2,
                         "name": cat_label.get(p["category"], ""), "item": cat_url},
                        {"@type": "ListItem", "position": 3, "name": p["name"],
                         "item": canonical},
                    ]}
        # Answer block: the plain answer to «سعر <name> في مصر», built only
        # from a price we actually verified (low) and its real check date.
        if low is not None:
            latest = product_latest_check(p)
            when = ("آخر تحديث للسعر يوم "
                    f"{latest.day} {AR_MONTHS[f'{latest.month:02d}']} {latest.year}."
                    if latest else "وقت آخر فحص للسعر غير معروف.")
            on_store = f" على {html.escape(low_store_label)}" if low_store_label else ""
            # The block under the product is built from this product's own
            # numbers (product_intro), not from a fixed paragraph with the
            # name swapped. The category link stays inside it.
            cat_sentence = ('شوف باقي '
                            + CATEGORY_SEO.get(p["category"],
                                               cat_label.get(p["category"], ""))
                            + ' وأسعارها')
            answer = product_intro(p, low, low_store_label,
                                   drop_pct_for(p["id"], low, history),
                                   html.escape(CATEGORY_SEO.get(
                                       p["category"], cat_label.get(p["category"], ""))))
            answer = answer.replace("</p>",
                                    ' <a href="../category/' + p["category"] + '.html">'
                                    + html.escape(cat_sentence) + '.</a></p>', 1)
        else:
            answer = ""
        cond_badge = '<span class="badge-lowest">مجدد</span>' if p.get("condition") == "refurbished" else ""
        price_rows = []
        shown_prices = [r["price"] for r in p["retailers"]
                        if r.get("store") not in NON_PAYING_STORES
                        and r.get("store") != "amazon"
                        and not r.get("stale") and not r.get("unavailable")
                        and r.get("in_stock", True) and not r.get("broken")
                        and isinstance(r.get("price"), (int, float)) and r["price"] > 0]
        shown_low = min(shown_prices) if shown_prices else None
        for r in p["retailers"]:
            if r.get("store") in NON_PAYING_STORES:
                continue        # a store that pays us nothing is not a comparison
            label = STORE_LABELS.get(r["store"], r["store"])
            if r.get("unavailable"):
                price_rows.append(
                    f'<div class="price-row"><span class="store">{html.escape(label)} '
                    f'<span class="tag-stale">(السعر غير متاح)</span></span><span class="val">—</span></div>')
                continue
            stale = ' <span class="tag-stale">(آخر ظهور)</span>' if r.get("stale") else ""
            oos = ' <span class="tag-stale">(غير متوفر)</span>' if r.get("in_stock") is False else ""
            if r.get("store") == "amazon":
                # AMAZON POLICY 2026-12-17: seller row with tracked buy
                # button and AMAZON_PRICE_TEXT instead of a price;
                # never lowest/badge/verdict/JSON-LD. Rows without our
                # tag stay hidden (no untracked click).
                aff = r.get("affiliate_url") or ""
                if SHOW_AMAZON and f"tag={AMAZON_TAG}" in aff and not r.get("broken"):
                    price_rows.append(
                        f'<div class="price-row amz-row"><span class="store">{html.escape(label)}{oos}</span>'
                        f'<span class="val"><a class="buy-btn amz" href="{html.escape(aff, quote=True)}" '
                        f'target="_blank" rel="noopener noreferrer nofollow sponsored">شوف السعر على أمازون</a></span></div>')
                continue
            if not is_tracked(r):
                # USER DECISION 2026-12-17: an untracked price is shown as a
                # plain store link — no affiliate tag, no rel=sponsored, no
                # «للعلم فقط» badge. Still never the lowest price, never a
                # buy button: that path stays tracked-only.
                if r.get("broken"):
                    continue
                # The jforce shortlink is one generic Jumia page for every
                # product: with no product URL of its own there is nothing to
                # send the visitor to, so the store shows as plain text.
                plain = r.get("url") or ("" if (r.get("affiliate_url") or "").startswith(JFORCE_PREFIX)
                                         else r.get("affiliate_url"))
                # OWNER RULE 2026-12-21, absolute: nothing on this site may send a
                # customer to a store without our affiliate link. An untracked
                # price is still shown as information, but as plain text - it is
                # no longer a link to anywhere.
                plain_html = html.escape(label)
                plain_badge = ('<span class="badge-lowest">أقل سعر معروض</span>'
                               if shown_low is not None and not r.get("stale")
                               and r.get("in_stock", True) and r["price"] == shown_low else "")
                price_rows.append(
                    f'<div class="price-row"><span class="store">{plain_html}'
                    f'{stale}{oos}</span>'
                    f'<span class="val">{fmt_price(r["price"])} <small>جنيه</small>{cond_badge}{plain_badge}</span></div>')
                continue
            row_buy = buy_url(r)
            store_html = (f'<a href="{html.escape(row_buy, quote=True)}" target="_blank" rel="noopener noreferrer nofollow sponsored">{html.escape(label)}</a>'
                          if (row_buy and r.get("store") not in NO_PAY_EGYPT) else html.escape(label))
            ship = ' <span class="tag-ship">شامل الشحن لمصر</span>' if r.get("free_shipping_egypt") else ""
            is_badge = (shown_low is not None and not r.get("stale") and not r.get("unavailable")
                        and r.get("in_stock", True) and r["price"] == shown_low)
            badge = '<span class="badge-lowest">أقل سعر معروض</span>' if is_badge else ""
            buy = buy_url(r)
            is_tracked_low = (low is not None and not r.get("stale") and not r.get("unavailable")
                              and r.get("in_stock", True) and r["price"] == low)
            buy_btn = (f'<a class="buy-btn" href="{html.escape(buy, quote=True)}" target="_blank" rel="noopener noreferrer nofollow sponsored">اشتري</a>'
                       if is_tracked_low and buy else "")
            warn = ""
            if r.get("note"):
                conv = (f' • السعر محوّل من {html.escape(("%g" % float(r["price_usd"])))}$ بسعر '
                        f'{html.escape(("%.2f" % float(r["fx_rate"])) if r.get("fx_rate") else "")}'
                        if r.get("price_usd") else "")
                warn = ('<details class="ship-warn"><summary>الشحن غالي</summary>'
                        f'<div class="ship-warn-body">{html.escape(r["note"])}{conv}</div></details>')
            price_rows.append(
                f'<div class="price-row"><span class="store">{store_html}{ship}{stale}{oos}</span>'
                f'<span class="val">{fmt_price(r["price"])} <small>جنيه</small>{cond_badge}{badge}{buy_btn}</span></div>'
                + warn)
        if p["verdict"] == "buy":
            verdict = f'<div class="verdict buy"><b>✓ اشتري دلوقتي</b><span class="why">{html.escape(p["verdict_reason"])}</span></div>'
        elif p["verdict"] == "wait":
            verdict = f'<div class="verdict wait"><b>استنى شوية</b><span class="why">{html.escape(p["verdict_reason"])}</span></div>'
        else:
            # No verdict: say why, in the same place, with no buy or wait label.
            note = null_verdict_note(p) or "مفيش سعر للمنتج ده دلوقتي"
            verdict = f'<div class="verdict note"><span class="why">{html.escape(note)}</span></div>'

        # Related products (2026-12-19 internal linking; reworked 2026-12-20):
        # ranked by what actually makes two products comparable - the same price
        # band first, then the same brand - and now ONE entry per model. The
        # colour/storage variants of a single phone used to fill three of the
        # six slots, so half of every click landed on a near-identical page.
        # Only products with a confirmed price can appear: a link to a card
        # with no number wastes the click.
        low_p = lowest_fresh(p)
        pbrand = brand_of(p["name"])
        pshort = short_name(p)

        # Model key: the same phone is listed under «ريلمي C85 برو» and
        # «ريلمي C85 Pro», and «ريدمي نوت 17» vs «شاومي ريدمي نوت 17». Comparing
        # the raw short name kept them apart, so the dedupe has to normalise the
        # brand word, the Arabic/Latin spelling and the spacing first.
        pkey = model_key(p)
        model_best = {}
        for q in by_cat.get(p["category"], []):
            if q["id"] == p["id"]:
                continue
            qlow = lowest_fresh(q)
            if qlow is None:
                continue
            key = model_key(q)
            if key == pkey:
                continue
            cur = model_best.get(key)
            if (cur is None
                    or (q["id"] in indexable, -qlow)
                    > (cur[1]["id"] in indexable, -cur[0])):
                model_best[key] = (qlow, q)

        def rel_key(item):
            qlow, q = item
            same_brand = bool(pbrand and brand_of(q["name"]) == pbrand)
            if low_p:
                ratio = qlow / low_p
                band = 0 if 0.6 <= ratio <= 1.6 else 1
                close = abs(ratio - 1)
            else:
                band, close = 1, 99
            return (band, 0 if same_brand else 1, close, q["name"])

        ranked = sorted(model_best.values(), key=rel_key)
        # Brand balance (2026-12-20): price band alone filled all eight slots
        # with Samsung phones for a Samsung page. Four per brand, then the rest
        # of the band gets its turn — that is the comparison a shopper makes.
        related, per_brand = [], {}
        for item in ranked:
            b = brand_of(item[1]["name"]) or ""
            if per_brand.get(b, 0) >= 4:
                continue
            per_brand[b] = per_brand.get(b, 0) + 1
            related.append(item)
            if len(related) >= 8:
                break
        if related:
            rel_items = []
            for qlow, q in related:
                why = []
                if pbrand and brand_of(q["name"]) == pbrand:
                    why.append("نفس الماركة")
                if low_p and 0.6 <= qlow / low_p <= 1.6:
                    why.append("قريب في السعر")
                reason = (" · " + "، ".join(why)) if why else ""
                rel_items.append(
                    f'<li><a href="{q["id"]}.html">{html.escape(short_name(q))}</a>'
                    f'<span>من {fmt_price(qlow)} جنيه{reason}</span></li>')
            rel_html = "<ul>" + "".join(rel_items) + "</ul>"
        else:
            rel_html = f'<p>شوف كل <a href="../index.html?cat={p["category"]}">{html.escape(cat_label.get(p["category"], ""))}</a>.</p>'

        # «قارن قبل ما تدفع» (2026-12-20): the product page used to end at a list
        # of similar items with no answer to the question the visitor arrived
        # with — «ده ولا ده؟». The nearest alternative in the same price band
        # now sits next to this product with both prices and both verdicts, and
        # one link opens its comparison. Facts only, from the same data the
        # price rows and the verdict come from.
        def vbadge(q):
            v = q.get("verdict")
            if v == "buy":
                return '<span class="verdict-badge buy">✓ اشتري</span>'
            if v == "wait":
                return '<span class="verdict-badge wait">استنى</span>'
            return '<span class="verdict-badge none">قارن بنفسك</span>'

        vs_html = ""
        if ranked and low_p is not None:
            qlow, q = ranked[0]
            diff = abs(qlow - low_p)
            # «البديل الأقرب» only when the two products share a model family
            # word (A17/A26, Note 15/Note 17). Two things that merely cost the
            # same — a serum and a micellar water — get the honest label, so the
            # block never claims a substitute that is not one.
            def family_tokens(qq):
                out = set()
                for w in model_key(qq).split():
                    stem = re.sub(r"\d+", "", w)
                    if len(stem) >= 2 or (len(stem) == 1 and re.search(r"\d", w)):
                        out.add(stem)
                return out

            close_label = "البديل الأقرب" if (family_tokens(p) & family_tokens(q)) else "أقرب حاجة في نفس السعر"
            if diff == 0:
                vs_note = "الاتنين بنفس أقل سعر معروض — افتح التاني وشوف مقارنة المتاجر بتاعته."
            else:
                vs_note = (f"{'التاني' if close_label != 'البديل الأقرب' else 'البديل'} "
                           f"{'أرخص' if qlow < low_p else 'أغلى'} بـ{fmt_price(diff)} جنيه "
                           "— افتحه وشوف مقارنة المتاجر بتاعته.")
            vs_html = (
                '<section class="vs"><h2>قارن قبل ما تدفع</h2><div class="vs-grid">'
                '<div class="vs-card"><span class="vs-tag">اللي في الصفحة دي</span>'
                f'<b>{html.escape(short_name(p))}</b>'
                f'<span class="vs-price">من {fmt_price(low_p)} جنيه</span>{vbadge(p)}</div>'
                '<div class="vs-mid">ضد</div>'
                f'<a class="vs-card" href="{q["id"]}.html"><span class="vs-tag">{close_label}</span>'
                f'<b>{html.escape(short_name(q))}</b>'
                f'<span class="vs-price">من {fmt_price(qlow)} جنيه</span>{vbadge(q)}</a>'
                '</div>'
                f'<p class="vs-note">{vs_note}</p></section>'
            )
        img_html = (f'<img class="card-img" style="max-width:100%;width:auto;height:auto" src="{html.escape(p["image"], quote=True)}" alt="{html.escape(p["name"], quote=True)}" loading="lazy" />'
                    if p.get("image") else "")
        og_image = (f'<meta property="og:image" content="{html.escape(p["image"], quote=True)}" />'
                    if p.get("image") else "")
        page = (PRODUCT_TEMPLATE
                .replace("__TITLE__", html.escape(title, quote=True))
                .replace("__DESC__", html.escape(pdesc, quote=True))
                .replace("__CANONICAL__", canonical)
                .replace("__ROBOTS__", robots)
                .replace("__OG_IMAGE__", og_image)
                .replace("__JSONLD__", json.dumps(ld_product, ensure_ascii=False, indent=2))
                .replace("__JSONLD2__", json.dumps(ld_crumb, ensure_ascii=False, indent=2))
                .replace("__ANSWER__", answer)
                .replace("__GA4__", ga4)
                .replace("__ADSENSE__", adsense)
                .replace("__CSS__", CSS)
                .replace("__CAT__", p["category"])
                .replace("__CAT_LABEL__", html.escape(cat_label.get(p["category"], "")))
                .replace("__H1__", html.escape("سعر " + short_name(p) + " في مصر"))
                .replace("__NAME__", html.escape(p["name"]))
                .replace("__SPEC__", html.escape(p.get("spec", "")))
                .replace("__IMG__", img_html)
                .replace("__PRICE_ROWS__", "".join(price_rows))
                .replace("__VERDICT__", verdict)
                .replace("__RELATED__", rel_html)
                .replace("__VS__", vs_html)
                .replace("__SEO_MODEL_LINK__", seo_pages.model_link_html(seo_pl, p))
                .replace("__AD_TOP__", ad_top)
                .replace("__AD_BOTTOM__", ad_bottom)
                .replace("__AD_PUSH__", AD_PUSH)
                .replace("__PID__", p["id"])
                .replace("__CHECKED_AR__", product_checked_ar(p))
                .replace("__AMAZON_NOTE__", AMAZON_NOTE)
                .replace("__HEADER_JS__", header_js({"id": p["id"], "name": p["name"]})))
        with open(os.path.join(PRODUCTS_DIR, p["id"] + ".html"), "w", encoding="utf-8") as f:
            f.write(page)

    # ---- Category landing pages (SEO 2026-12-17): a real URL per category so
    # «أسعار الموبايلات في مصر» has somewhere to land, and every product page
    # gets a static crawl path (the store grid itself is JS-rendered).
    os.makedirs(CATEGORY_DIR, exist_ok=True)
    for fn in os.listdir(CATEGORY_DIR):
        if fn.endswith(".html") and fn[:-5] not in by_cat:
            os.remove(os.path.join(CATEGORY_DIR, fn))
    cat_pages = []
    for cid, plist in by_cat.items():
        label = cat_label.get(cid, cid)
        # Cheapest-first was tried and reverted the same day: the phones
        # category opened on 60-pound accessories, which reads as a junk page.
        # Keep the neutral order (priced products first, then by name).
        plist = sorted(plist, key=lambda x: (lowest_fresh(x) is None, x["name"]))
        items = []
        for q in plist:
            qlow = shown_lowest(q)
            cond = ' <span class="badge-lowest">مجدد</span>' if q.get("condition") == "refurbished" else ""
            price = (f'<span class="p">أقل سعر معروض <b>{fmt_price(qlow)}</b> جنيه{cond}</span>'
                     if qlow is not None else '<span class="p">قارن الأسعار</span>')
            thumb = (f'<img class="cat-thumb" src="{html.escape(q["image"], quote=True)}" alt="" loading="lazy" />'
                     if q.get("image") else '<span class="cat-thumb ph" aria-hidden="true"></span>')
            items.append(f'<li>{thumb}<div class="cat-main"><a href="../products/{q["id"]}.html">{html.escape(q["name"])}</a>{price}</div></li>')
        cat_url = SITE + f"category/{cid}.html"
        hlabel = CATEGORY_SEO.get(cid, label)
        cheapest = None
        for q in plist:
            ql = lowest_fresh(q)
            if ql is not None and (cheapest is None or ql < cheapest[0]):
                cheapest = (ql, q)
        if cheapest:
            ctitle = f"أسعار {hlabel} في مصر — {len(plist)} منتج من {cheapest[0]:,} جنيه"
        else:
            ctitle = f"أسعار {hlabel} في مصر — {len(plist)} منتج"
        if len(ctitle) > 60:
            ctitle = f"أسعار {hlabel} في مصر — {len(plist)} منتج"
        latest = max((c for c in (product_latest_check(q) for q in plist) if c), default=None)
        when = (f"آخر تحديث للأسعار يوم {latest.day} {AR_MONTHS[f'{latest.month:02d}']} {latest.year}."
                if latest else "")
        if cheapest:
            cdesc = (f"أسعار {hlabel} في مصر: {len(plist)} منتج، وأرخصهم "
                     f"{short_name(cheapest[1])} بـ{cheapest[0]:,} جنيه. {when} قارن قبل ما تدفع.")
        else:
            cdesc = (f"أسعار {hlabel} في مصر: {len(plist)} منتج بنقارن سعرهم في أكتر من متجر. {when}")
        if len(cdesc) > 160:
            cdesc = cdesc[:157].rsplit(" ", 1)[0] + "…"
        intro = (f"دي كل {hlabel} اللي عندنا أسعارها في مصر: {len(plist)} منتج، ولكل واحد "
                 f"أرخص سعر من متجر بنشتغل معاه. {when}")
        if cheapest:
            cq = cheapest[1]
            cstore = ""
            for r in cq["retailers"]:
                if (not r.get("stale") and not r.get("unavailable")
                        and r.get("in_stock", True) and is_tracked(r)
                        and r.get("price") == cheapest[0]):
                    cstore = STORE_LABELS.get(r["store"], r["store"])
                    break
            intro += (f" أرخص حاجة في الصفحة دلوقتي {html.escape(short_name(cq))} بـ"
                      f"{cheapest[0]:,} جنيه" + (f" على {html.escape(cstore)}" if cstore else "")
                      + ".")
        intro += " السعر بيتغير بسرعة، فافتح المنتج عشان تشوف مقارنة المتاجر قبل ما تدفع."
        ld_list = {"@context": "https://schema.org", "@type": "ItemList",
                   "name": f"أسعار {label} في مصر",
                   "itemListElement": [
                       {"@type": "ListItem", "position": i, "name": q["name"],
                        "url": SITE + f"products/{q['id']}.html"}
                       for i, q in enumerate(plist, 1)]}
        ld_crumb_cat = {"@context": "https://schema.org", "@type": "BreadcrumbList",
                        "itemListElement": [
                            {"@type": "ListItem", "position": 1, "name": "الرئيسية",
                             "item": SITE},
                            {"@type": "ListItem", "position": 2, "name": label,
                             "item": cat_url}]}
        others = " ".join(f'<a href="{o["id"]}.html">{html.escape(o["label"])}</a>'
                          for o in cats if o["id"] not in ("all", cid))
        # The category list gets its unit after the tenth product: far enough
        # down not to sit over the list like a banner, close enough to be seen
        # on a long one. A short list puts it at the end instead.
        if ad_cat and len(items) > 12:
            ad_cat_html = ad_cat + '<ul class="cat-list">' + "".join(items[10:]) + "</ul>"
            items_html = "".join(items[:10])
        else:
            # No slot configured (or a short list): the whole list renders and
            # the unit, if any, sits after it. Never drop items to make room.
            ad_cat_html = ad_cat
            items_html = "".join(items)
        page = (CATEGORY_TEMPLATE
                .replace("__TITLE__", html.escape(ctitle, quote=True))
                .replace("__DESC__", html.escape(cdesc, quote=True))
                .replace("__CANONICAL__", cat_url)
                .replace("__JSONLD__", json.dumps(ld_list, ensure_ascii=False, indent=2))
                .replace("__JSONLD2__", json.dumps(ld_crumb_cat, ensure_ascii=False, indent=2))
                .replace("__GA4__", ga4)
                .replace("__ADSENSE__", adsense)
                .replace("__CSS__", CSS)
                .replace("__LABEL__", html.escape(hlabel))
                .replace("__INTRO__", intro)
                .replace("__ITEMS__", items_html)
                .replace("__AD_CAT__", ad_cat_html)
                .replace("__AD_PUSH__", AD_PUSH)
                .replace("__SEO_HUB__", seo_pages.hub_html(seo_pl, cid))
                .replace("__OTHERS__", others)
                .replace("__AMAZON_NOTE__", AMAZON_NOTE)
                .replace("__HEADER_JS__", header_js(None)))
        with open(os.path.join(CATEGORY_DIR, cid + ".html"), "w", encoding="utf-8") as f:
            f.write(page)
        cat_pages.append((cat_url, latest.date().isoformat() if latest else updated))

    n404 = fill_404_links(data, products)
    print(f"404 page: {n404} category links with live counts and prices")
    redirect_problems = check_old_prefix_redirect()
    if redirect_problems:
        print("\nREDIRECT GUARD - the old-prefix redirect is not safe to publish:")
        for pr in redirect_problems:
            print(f"  * {pr}")
        sys.exit(1)

    # Programmatic pages are written here: after the product and category
    # pages that link to them, before the sitemap that lists them.
    seo_rows = seo_pages.render(seo_pl, {"ga4": ga4, "adsense": adsense})
    print(f"seo pages written: {len(seo_rows)}")
    # The rebuild job commits whatever this build wrote, but its `git add` list
    # lives in the workflow file and the deploy token may not edit workflows.
    # Staging the programmatic folders here keeps them inside that same commit,
    # so a price update refreshes these pages too. A local build never touches
    # the index: this runs only inside GitHub Actions.
    if os.environ.get("GITHUB_ACTIONS"):
        try:
            import subprocess
            subprocess.run(["git", "add", "--", "price", "brand", "cheapest",
                            "compare", "drops.html", "cheapest.html",
                            "sitemap-seo.xml"], cwd=HERE, check=False,
                           capture_output=True)
        except Exception as exc:  # a staging miss must not fail the build
            print(f"WARNING: could not stage the seo pages: {exc!r}")

    # ---- Sitemap: homepage + category pages + every product page. lastmod is    # the real last check date per URL (a frozen lastmod stops Google
    # recrawling, which is fatal for a price site).
    site_lm = max((lm for _, lm in cat_pages), default=updated)
    sitemap_urls = [(SITE, site_lm, "daily", "1.0")]
    for cat_url, lm in cat_pages:
        sitemap_urls.append((cat_url, lm, "daily", "0.9"))
    # Trust pages: real pages with real content, so they belong in the index.
    for trust in ("about.html", "contact.html", "editorial-policy.html", "guides/", "guides/choose-phone.html", "guides/compare-appliance-prices.html", "guides/water-heater-guide.html", "guides/washing-machine-guide.html", "guides/buy-now-or-wait.html"):  # editorial guides + trust pages go in the core sitemap
        sitemap_urls.append((SITE + trust, updated, "monthly", "0.5"))
    # The sitemap lists what we want indexed, not everything the database
    # holds: the noindexed pages are left out (2026-12-20).
    for p in products:
        if p["id"] not in indexable:
            continue
        latest = product_latest_check(p)
        sitemap_urls.append((SITE + f"products/{p['id']}.html",
                             latest.date().isoformat() if latest else updated,
                             "daily", "0.8"))
    # SEO 2026-12-17: one 859-URL file that Search Console never fetched is
    # replaced by a sitemap index plus small files: a core file with the
    # homepage and the 21 category pages (the pages that carry the internal
    # links), and the product pages in four chunks. Small files are cheaper for
    # Googlebot to fetch and a single bad fetch no longer hides the whole site.
    def urlset(rows):
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                + "".join(
                    f'  <url>\n    <loc>{loc}</loc>\n    <lastmod>{lm}</lastmod>\n'
                    f'    <changefreq>{cf}</changefreq>\n    <priority>{pr}</priority>\n  </url>\n'
                    for loc, lm, cf, pr in rows)
                + '</urlset>\n')

    core_rows = sitemap_urls[:10 + len(cat_pages)]
    product_rows = sitemap_urls[10 + len(cat_pages):]
    CHUNKS = 4
    size = max(1, -(-len(product_rows) // CHUNKS))
    chunks = [product_rows[i:i + size] for i in range(0, len(product_rows), size)] or [[]]

    parts = []
    with open(os.path.join(HERE, "sitemap-core.xml"), "w", encoding="utf-8") as f:
        f.write(urlset(core_rows))
    parts.append((SITE + "sitemap-core.xml", max((lm for _, lm, _, _ in core_rows), default=updated)))
    for n, rows in enumerate(chunks, 1):
        name = f"sitemap-products-{n}.xml"
        with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
            f.write(urlset(rows))
        parts.append((SITE + name, max((lm for _, lm, _, _ in rows), default=updated)))
    # Drop chunk files left over from a previous build with more chunks.
    for fn in os.listdir(HERE):
        if fn.startswith("sitemap-products-") and fn.endswith(".xml"):
            try:
                n = int(fn[len("sitemap-products-"):-4])
            except ValueError:
                continue
            if n > len(chunks):
                os.remove(os.path.join(HERE, fn))

    # The programmatic pages get their own small file: one more fetch for
    # Googlebot, and a change in the catalogue can never hide the product URLs.
    if seo_rows:
        with open(os.path.join(HERE, "sitemap-seo.xml"), "w", encoding="utf-8") as f:
            f.write(urlset(seo_rows))
        parts.append((SITE + "sitemap-seo.xml",
                      max((lm for _, lm, _, _ in seo_rows), default=updated)))

    index = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
             + "".join(f'  <sitemap>\n    <loc>{loc}</loc>\n    <lastmod>{lm}</lastmod>\n  </sitemap>\n'
                       for loc, lm in parts)
             + '</sitemapindex>\n')
    with open(OUT_SITEMAP, "w", encoding="utf-8") as f:
        f.write(index)
    # A second, never-before-used path for the same index. Search Console has
    # reported "couldn't fetch" on /sitemap.xml since 5 Dec with no fetch
    # attempt logged, so this copy tests whether that path is what Google
    # chokes on; if it reads, robots.txt moves to this one.
    with open(os.path.join(HERE, "sitemap-index.xml"), "w", encoding="utf-8") as f:
        f.write(index)

    # ---- robots.txt (build.py only ever writes these files; it never deletes
    # unknown root files such as google*.html Search Console verification files).
    robots = ("User-agent: *\nAllow: /\n\n"
              "# Source files and app binaries are not pages: keep the crawl on\n"
              "# real pages so the product URLs get crawled instead.\n"
              "Disallow: /worker/\n"
              "Disallow: /*.apk$\n\n"
              f"Sitemap: {SITE}sitemap.xml\n")
    with open(OUT_ROBOTS, "w", encoding="utf-8") as f:
        f.write(robots)

    page = build_partners_page()
    if page:
        with open(OUT_PARTNERS, "w", encoding="utf-8") as f:
            f.write(page)
    view = build_partner_view()
    if view:
        with open(os.path.join(HERE, "partner.html"), "w", encoding="utf-8") as f:
            f.write(view)

        # ---- no free exits, checked against the files just written -------------
    import glob
    built = [("index.html", os.path.join(HERE, "index.html"))]
    built += [(os.path.relpath(f, HERE), f) for f in glob.glob(os.path.join(PRODUCTS_DIR, "*.html"))]
    built += [(os.path.relpath(f, HERE), f) for f in glob.glob(os.path.join(HERE, "category", "*.html"))]
    pages = []
    for name, path in built:
        try:
            with open(path, encoding="utf-8") as fh:
                pages.append((name, fh.read()))
        except OSError:
            continue
    assert_no_untracked_store_links(pages)
    print(f"no free exits: {len(pages)} pages scanned, every store link carries our tag")

    print(f"OK: {len(products)} products, {len(cats)-1} categories with products, "
          f"{len(products)} product pages -> {OUT_HTML} ({len(html_out)} bytes)"
          + (f" [GA4 {ga4_id}]" if ga4_id else " [no GA4]")
          + (f" [HIDDEN (not ready, no tracked buy link): {len(hidden_ids)}: "
             f"{', '.join(hidden_ids)}]" if hidden_ids else ""))

    # Last thing in every build: did this commit quietly undo a verified fix?
    # See invariants.py. A violation fails the job, so the rebuild workflow
    # turns it into a red run and an email rather than a silent publish.
    try:
        import invariants
        violations = invariants.check(data, history, os.path.join(HERE, "check_report.json"))
    except Exception as exc:  # a guard that crashes must not look like a pass
        violations = [f"the invariant check itself failed: {exc!r}"]
    if violations:
        print("\nINVARIANT VIOLATION - this commit regressed products.json:")
        for v in violations:
            print(f"  * {v}")
        print("Refusing to publish a build from this data.")
        sys.exit(1)

if __name__ == "__main__":
    main()

