// ishtryemta live-search worker — Cloudflare Workers (free tier, 100k req/day)
// GET /search?q=...  -> live product results from Jumia (+ Noon when reachable)
// GET /go?store=jumia&url=<product-url> -> 302 to the harvested JForce deep link; 404 when none was harvested (never a plain Jumia URL — zero commission).
// POST /event -> record one anonymous demand-intel event (analytics.js) — R2: sharded ANALYTICS_KV, rate-limited, kill-switch
// GET /stats?days=N -> aggregated demand stats for stats.html / top20.py — R2: Bearer STATS_TOKEN, Cairo days — R3: bulk reads (~90 KV ops for 30 days)
// GET / -> status JSON
// The store (aboyehea.github.io/ishtryemta) calls /search when the local catalog has few/no hits,
// so no visitor search ever ends empty. Affiliate links for catalog products stay pre-generated;
// live results use the deep-link map below (grows as more links are harvested).

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36';
// Jumia bot identity — VERIFIED live 2026-12-06: jumia.com.eg's Cloudflare
// wall 403s browser UAs but lets a self-identifying bot UA through, per
// jumia.com.eg/robots.txt (scraping permitted if the UA clearly identifies
// the bot + owner and stays under 200 req/min). Use ONLY for jumia.com.eg
// fetches; Noon/Amazon keep the browser UA. Our volume (one fetch per
// search / resolve) is far below the 200/min allowance.
const BOT_UA = 'IshtryemtaBot/1.0 (+https://aboyehea.github.io/ishtryemta/)';
const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type, Authorization' };

// --- DEMAND INTEL BEGIN ---
// «ذكاء الطلب والأفلييت» (2026-12-06؛ الجولة الثانية R2 2026-12-06):
// تسجيل أحداث مجهولة المصدر من المتصفح (analytics.js) وتجميعها في KV
// ثم عرضها عبر GET /stats. عدّادات فقط: نص بحث + slug منتج + متجر +
// نوع حدث + يوم/ساعة. لا IP ولا User-Agent ولا كوكيز ولا أي معرّف —
// ولا تُقرأ أي ترويسة تعريف في هذا القسم إطلاقًا.
//
// R2 — التغييرات الجوهرية عن R1:
//  1) عدّادات مُجزّأة: كل ساعة لها DI_SHARDS أجزاء (s0..s7) يختار
//     الحدث أحدها عشوائيًا؛ /stats يجمعها. يقلل فقدان التزامن ولا يلغيه.
//  2) namespace مستقل ANALYTICS_KV بدل مشاركة PUSH_SUBS (عزل عن Web Push).
//     غياب الـ binding لا يكسر شيئًا: /event يتخطى بصمت، /stats يرد 503.
//  3) /stats محمي بـ Bearer STATS_TOKEN (سر Worker يضبطه المالك).
//  4) حد معدل عام بلا IP (60 حدثًا/دقيقة لكل isolate) + مفتاح إيقاف
//     di:kill + عدّادات مراقبة تُحفظ في di:ops:<date>.
//  5) العرض اليومي بتوقيت القاهرة (Africa/Cairo)؛ التخزين يبقى UTC.
// R3 (2026-12-07) — قراءة جماعية (bulk reads) في /stats: بدل get منفصل
//     لكل مفتاح (حتى ~5,760 عملية في استدعاء واحد لنافذة 30 يومًا — فوق
//     حد الـ 1,000 عملية/استدعاء)، تُقرأ المفاتيح بدفعات 100 عبر
//     kv.get(array, 'json') — كل دفعة تُحتسب عملية واحدة. نافذة 30 يومًا
//     كاملة تكلف ~90 عملية بدل ~5,800. لا cron ولا D1 ولا rollup ولا أي
//     بنية جديدة — نفس الـ namespace ونفس المفاتيح ونفس التجميع.
//     المصدر: developers.cloudflare.com/kv/api/read-key-value-pairs
//     (محدَّثة 2026-12-01، جُلبت 2026-12-06): «get(keys) — Max: 100 keys»
//     و«bulk read operations ... count as a single operation against the
//     1,000 operation limit». كل مفتاح داخل الدفعة ما زال يُحسب قراءة
//     ضمن حد الـ 100K قراءة/يوم — القراءات لا العمليات هي ما يُحسب هنا.
// حدود مجانية موثقة (TESTS_R2.md): KV ‏100K قراءة/يوم، 1K كتابة/يوم،
// كتابة واحدة/ثانية لنفس المفتاح — القيد الحقيقي هو الـ 1K كتابة/يوم.
const DI_PREFIX = 'di:day:';
const DI_TTL_SECONDS = 90 * 24 * 3600; // 90 يومًا — حذف تلقائي للمستندات القديمة
const DI_MAX_DAYS = 30;
const DI_MAX_BODY_BYTES = 8192;
const DI_SLUG_RE = /^[a-z0-9][a-z0-9\-]{0,80}$/;
const DI_STORES = { jumia: 1, noon: 1, amazon: 1 };
const DI_SHARDS = 8; // أجزاء العدّاد لكل ساعة (R2 — تزامن KV)
const DI_KILL_KEY = 'di:kill'; // مفتاح إيقاف: وجوده يوقف التسجيل
const DI_OPS_PREFIX = 'di:ops:';
const DI_TOP_SEARCHES_MIN = 3; // عتبة عرض نص بحث في التقارير (R2 — خصوصية)
const DI_RATE_LIMIT_PER_MINUTE = 60; // حد عام لكل isolate، بلا أي أثر IP
const DI_OPS_FLUSH_MS = 10 * 60 * 1000; // حفظ عدّادات المراقبة كل 10 دقائق كحد أقصى
const DI_BULK_GET_MAX_KEYS = 100; // حد Cloudflare للقراءة الجماعية: 100 مفتاح لكل get (أكثر من ذلك = 400)
const DI_STATS_OPS_BUDGET = 950; // سقف دفاعي لعمليات KV في استدعاء /stats واحد (الحد الرسمي 1,000؛ هامش 50)
// --- DEMAND INTEL END ---

// Noon affiliate tracking — VERIFIED live 2026-12-05 01:24: identical on every
// generated Noon affiliate link (custom product link + UAE/KSA homepage links).
// Appended to every Noon buyUrl the worker returns.
const NOON_UTM = 'utm_campaign=CMP2ce0b63a6a1anoon&utm_medium=AFF5ba6fa48ec76&adjust_deeplink_js=1&utm_source=C1000264L';
function withNoonUtm(url) {
  return url + (url.includes('?') ? '&' : '?') + NOON_UTM;
}

// --- WEB PUSH BEGIN ---
// Web Push (RFC 8291 aes128gcm + VAPID RFC 8292) for price-alert notifications.
// Subscriptions live in the KV namespace bound as PUSH_SUBS (created with
// cf_admin.py: namespace "ishtryemta-push-subs"). VAPID_PRIVATE_KEY is a Worker
// secret (never in this file); the public key is public by design and is
// embedded in the site JS too.
const VAPID_PUBLIC_KEY = 'BMnbDJLpxGorD4jcATEuzUU92Ijes1KIDuwKvs7KHdfVg2jlh4R5LPnBut7MfGmGhIU1YsS9XNXuIF3Xd2rw_QM';
const VAPID_SUBJECT = 'mailto:pubgtrawry123@gmail.com';

function b64urlEncode(buf) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function b64urlDecode(str) {
  const b64 = str.replace(/-/g, '+').replace(/_/g, '/') + '=='.slice(0, (4 - (str.length % 4)) % 4);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function concatBytes(...arrs) {
  const total = arrs.reduce((n, a) => n + a.length, 0);
  const out = new Uint8Array(total);
  let off = 0;
  for (const a of arrs) { out.set(a, off); off += a.length; }
  return out;
}

function u16be(n) {
  return new Uint8Array([(n >> 8) & 0xff, n & 0xff]);
}

async function hmacSha256(keyBytes, dataBytes) {
  const key = await crypto.subtle.importKey('raw', keyBytes, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', key, dataBytes));
}

// WebCrypto ECDSA returns raw r||s (64 bytes) on modern runtimes (Workers,
// current browsers, Node 24). Older runtimes returned DER — handle both.
function ecdsaSigToRaw(sig) {
  const b = new Uint8Array(sig);
  if (b.length === 64) return b;
  return derToRaw(b);
}

// Legacy DER -> raw r||s (64 bytes).
function derToRaw(der) {
  const b = new Uint8Array(der);
  let off = 2; // skip 0x30 + short-form length (P-256 DER is always < 128 bytes)
  if (b[1] & 0x80) off = 2 + (b[1] & 0x7f); // long-form length (defensive)
  if (b[off] !== 0x02) throw new Error('bad DER');
  const lenR = b[off + 1];
  let r = b.slice(off + 2, off + 2 + lenR);
  off = off + 2 + lenR;
  if (b[off] !== 0x02) throw new Error('bad DER');
  const lenS = b[off + 1];
  let s = b.slice(off + 2, off + 2 + lenS);
  const strip = (x) => { while (x.length > 32 && x[0] === 0) x = x.slice(1); return x; };
  r = strip(r); s = strip(s);
  const out = new Uint8Array(64);
  out.set(r, 32 - r.length);
  out.set(s, 64 - s.length);
  return out;
}

async function vapidJwt(audience, privateKeyB64) {
  const pub = b64urlDecode(VAPID_PUBLIC_KEY);
  const jwk = {
    kty: 'EC', crv: 'P-256',
    x: b64urlEncode(pub.slice(1, 33)), y: b64urlEncode(pub.slice(33, 65)),
    d: b64urlEncode(b64urlDecode(privateKeyB64)),
  };
  const key = await crypto.subtle.importKey('jwk', jwk, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
  const header = b64urlEncode(new TextEncoder().encode(JSON.stringify({ typ: 'JWT', alg: 'ES256' })));
  const payload = b64urlEncode(new TextEncoder().encode(JSON.stringify({
    aud: audience,
    exp: Math.floor(Date.now() / 1000) + 12 * 3600,
    sub: VAPID_SUBJECT,
  })));
  const input = header + '.' + payload;
  const sig = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, new TextEncoder().encode(input));
  return input + '.' + b64urlEncode(ecdsaSigToRaw(sig));
}

// Encrypt one payload for one subscription (RFC 8291 aes128gcm).
// Returns {body, salt, serverPub} ready for POST to subscription.endpoint.
async function encryptPush(sub, payloadObj) {
  const clientPub = b64urlDecode(sub.keys.p256dh);
  const auth = b64urlDecode(sub.keys.auth);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const serverKeys = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
  const serverPub = new Uint8Array(await crypto.subtle.exportKey('raw', serverKeys.publicKey));
  const clientKey = await crypto.subtle.importKey('raw', clientPub, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
  const sharedSecret = new Uint8Array(await crypto.subtle.deriveBits({ name: 'ECDH', public: clientKey }, serverKeys.privateKey, 256));
  // HKDF-Extract + Expand, done explicitly with HMAC (WebCrypto HKDF cannot
  // expand from an already-extracted PRK).
  const prk = await hmacSha256(auth, sharedSecret);
  const info = (label) => concatBytes(
    new TextEncoder().encode('Content-Encoding: ' + label), new Uint8Array([0]),
    new TextEncoder().encode('P-256'), new Uint8Array([0]),
    u16be(clientPub.length), clientPub, u16be(serverPub.length), serverPub,
  );
  const cek = (await hmacSha256(prk, concatBytes(info('aes128gcm'), new Uint8Array([1])))).slice(0, 16);
  const nonce = (await hmacSha256(prk, concatBytes(info('nonce'), new Uint8Array([1])))).slice(0, 12);
  const record = concatBytes(new TextEncoder().encode(JSON.stringify(payloadObj)), new Uint8Array([2]));
  const aesKey = await crypto.subtle.importKey('raw', cek, { name: 'AES-GCM' }, false, ['encrypt']);
  const ciphertext = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce }, aesKey, record));
  return { body: ciphertext, salt: b64urlEncode(salt), serverPub: b64urlEncode(serverPub) };
}

async function sendWebPush(sub, payloadObj, env) {
  const audience = new URL(sub.endpoint).origin;
  const jwt = await vapidJwt(audience, env.VAPID_PRIVATE_KEY);
  const enc = await encryptPush(sub, payloadObj);
  const res = await fetch(sub.endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/octet-stream',
      'Content-Encoding': 'aes128gcm',
      'Encryption': 'salt=' + enc.salt,
      'Crypto-Key': 'dh=' + enc.serverPub + '; p256ecdsa=' + VAPID_PUBLIC_KEY,
      'Authorization': 'vapid t=' + jwt + ', k=' + VAPID_PUBLIC_KEY,
      'Urgency': 'high',
      'TTL': '86400',
    },
    body: enc.body,
  });
  return res.status;
}
// --- WEB PUSH END ---

// Jumia product-URL tail -> harvested JForce deep link (jmia.io). Update when new links are harvested.
// Tails are the unique id at the end of the Jumia product URL (mpg... or the numeric id).
const JUMIA_DEEP = {
  '116159564': 'https://jmia.io/AaTa1ls', // lattafa-khamrah-edp-100ml
  '130235562': 'https://jmia.io/KD456Lw', // pampers-baby-dry-size-1-60
  '133608272': 'https://jmia.io/chrhlbX', // mora-engraved-f93-blanket-220x240
  '133711734': 'https://jmia.io/k1nQPjg', // mora-perla-l76-blanket-220x240
  '133915272': 'https://jmia.io/GGbYAes', // olympic-heater-turbo
  '133953278': 'https://jmia.io/jIFp6MT', // pampers-complete-clean-wipes-64
  '134004202': 'https://jmia.io/O0aUhEm', // philips-airfryer-hd9270
  '134057213': 'https://jmia.io/RN58Hnx', // casio-f-91w-1dg
  '134233475': 'https://jmia.io/Z3B8PUR', // adidas-lite-racer-4-0
  '134268906': 'https://jmia.io/Fo9mfyI', // lattafa-yara-elixir-edp-100ml
  '134292045': 'https://jmia.io/zsx6Qky', // mora-perla-g18-blanket-220x240
  '134515924': 'https://jmia.io/rqXbuYA', // infinix-note-60
  '134530951': 'https://jmia.io/5GjKqCf', // fresh-cooker-jumbo
  '134680415': 'https://jmia.io/8SUbIUW', // adidas-galaxy-7
  '134699146': 'https://jmia.io/SQwhgdv', // cerave-foaming-cleanser-236ml
  '134739651': 'https://jmia.io/qUfgeyP', // garnier-fast-bright-vitamin-c-serum-30ml
  '134922979': 'https://jmia.io/v9lq9fH', // panasonic-vacuum
  '134989838': 'https://jmia.io/ptx2kOG', // fresh-fridge-369
  '135148900': 'https://jmia.io/U882uO2', // adidas-runfalcon-6
  '135175152': 'https://jmia.io/nEtIgGC', // redmi-17-5g
  '135443390': 'https://jmia.io/ggnaPN3', // redmi-note-14-pro
  '135493618': 'https://jmia.io/BHqDSwn', // haier-washer-11
  '30915897': 'https://jmia.io/Qa3R5cD', // maybelline-lash-sensational-sky-high-mascara
  '39067424': 'https://jmia.io/2EjZ0dn', // olympic-heater-mech
  '46125726': 'https://jmia.io/6FRhx5T', // johnsons-baby-shampoo-500ml
  'mpg1114698': 'https://jmia.io/liDcRua', // lattafa-yara-edp-100ml
  'mpg3959075': 'https://jmia.io/PqCns6s', // zanussi-washer-8
  'mpg3968142': 'https://jmia.io/1hUzHuf', // redmi-note-15
  'mpg3968961': 'https://jmia.io/8qjyMLC', // galaxy-a17
  '134071677': 'https://jmia.io/LqKO3EE', // hp-victus-15-fa2013dx
  '134272592': 'https://jmia.io/lVurOjg', // braun-hand-blender-mq20001mwh
  '134376719': 'https://jmia.io/vl3KYAK', // lenovo-ideapad-slim-3-15irh10-i7
  '134450541': 'https://jmia.io/leCUM6j', // tornado-55ua5300e
  '134984131': 'https://jmia.io/FZoUJpK', // tefal-airfryer-ey2418eg-5l
  '135107257': 'https://jmia.io/SMDwNw9', // fresh-airfryer-faf-d1500b-5l
  '135115067': 'https://jmia.io/sHjQy4H', // hp-15-fd2003ne
  '135291561': 'https://jmia.io/7nx6iyx', // kenwood-mixer-khh01-000si
  '135403905': 'https://jmia.io/MgIzJdv', // asus-vivobook-15-x1504ma-bq853w
  'mpg3898417': 'https://jmia.io/JAGKg1T', // xiaomi-redmi-buds-6-active
  'mpg3964923': 'https://jmia.io/SvOQ107', // philips-airfryer-hd9200-91
  'mpg765612': 'https://jmia.io/rE6EyJ2', // microsoft-xbox-wireless-controller-carbon-black
};

function deepLinkFor(url) {
  for (const [tail, link] of Object.entries(JUMIA_DEEP)) {
    if (url.includes(tail)) return link;
  }
  return null;
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...CORS, 'Cache-Control': 'public, max-age=300' },
  });
}

// --- DEMAND INTEL BEGIN ---
// دوال «ذكاء الطلب والأفلييت» — تحقق صارم من الأحداث، تجميع في KV، إحصائيات.
// الأحداث المقبولة (قائمة سماح — أي حقل خارجها يُحذف، وأي قيمة خارج
// النطاق ترفض الحدث كله):
//   {type:'search', q, shown:[{id, tracked, verdict, stores:{noon:0|1, jumia:0|1}}], liveShown:[{store, tracked, id?}]}
//   {type:'click', store, kind:'buy'|'store'|'fallback', id?, tracked, live}
//   {type:'view', id}
//   {type:'link_search', store, matched?}
// لا يُقرأ أي ترويسة تعريف (IP / User-Agent / CF-Connecting-IP) هنا أبدًا.
// R2: التخزين UTC مُجزّأ (8 أجزاء/ساعة) في ANALYTICS_KV؛ العرض اليومي
// بتوقيت القاهرة؛ نص بحث شخصي يُسقط ولا يُحفظ إطلاقًا.

function diValidSlug(s) { return typeof s === 'string' && DI_SLUG_RE.test(s); }

/* تحويل الأرقام العربية المشرقية (٠-٩) والفارسية (۰-۹) إلى أرقام غربية. */
function diNormalizeDigits(s) {
  return String(s || '').replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)))
    .replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)));
}

/* هل نص البحث يبدو بيانات شخصية؟ (دفاع ثانٍ بعد تنقية analytics.js —
   المتصفح قد يكون نسخة قديمة أو الحدث مرسلًا يدويًا). القواعد:
   بريد (@)، رابط، رقم هاتف، سلسلة أرقام ≥7 متتالية، مجموع أرقام ≥11
   (هاتف/رقم قومي بفواصل)، أو رموز فقط بلا حروف ولا أرقام. */
function diLooksPersonal(q) {
  const s = diNormalizeDigits(q);
  if (/@/.test(s)) return true;
  if (/https?:\/\/|www\./i.test(s)) return true;
  if (/^\+?[\d\s\-().]{8,}$/.test(s)) return true;
  if (/\d{7,}/.test(s)) return true;
  const digits = s.replace(/\D/g, '');
  if (digits.length >= 11) return true;
  if (!/[A-Za-z\u0600-\u06FF0-9]/.test(s)) return true;
  return false;
}

function diValidateEvent(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return null;
  const t = body.type;
  if (t === 'search') {
    if (typeof body.q !== 'string') return null;
    const q = body.q.trim().replace(/\s+/g, ' ');
    if (!q || q.length > 60) return null;
    // نص شخصي: يُسقط من عدّاد البحث ولا يُحفظ (يُحتسب في المراقبة فقط).
    const personal = diLooksPersonal(q);
    const shown = Array.isArray(body.shown) ? body.shown.slice(0, 20) : [];
    const liveShown = Array.isArray(body.liveShown) ? body.liveShown.slice(0, 12) : [];
    const cleanShown = [];
    for (const s of shown) {
      if (!s || !diValidSlug(s.id)) continue;
      // لقطة حالة كل متجر داخل الكرت (R2): 1 = رابط متتبَّع ظاهر،
      // 0 = صف معروض «للعلم فقط»، غياب المفتاح = لا صف لهذا المتجر.
      const stores = {};
      if (s.stores && typeof s.stores === 'object') {
        for (const st of ['noon', 'jumia']) {
          const v = s.stores[st];
          if (v === 1 || v === 0) stores[st] = v;
          else if (v === true) stores[st] = 1;
          else if (v === false) stores[st] = 0;
        }
      }
      cleanShown.push({ id: s.id, tracked: s.tracked === true, verdict: s.verdict === 'buy' ? 'buy' : 'wait', stores });
    }
    const cleanLive = [];
    for (const s of liveShown) {
      if (!s || !DI_STORES[s.store]) continue;
      cleanLive.push({ store: s.store, tracked: s.tracked === true, id: diValidSlug(s.id) ? s.id : null });
    }
    return { type: 'search', q: personal ? null : q, personal, shown: cleanShown, liveShown: cleanLive };
  }
  if (t === 'click') {
    if (!DI_STORES[body.store]) return null;
    if (body.kind !== 'buy' && body.kind !== 'store' && body.kind !== 'fallback') return null;
    if (body.id != null && !diValidSlug(body.id)) return null;
    return { type: 'click', store: body.store, kind: body.kind, id: body.id || null, tracked: body.tracked === true, live: body.live === true };
  }
  if (t === 'view') {
    if (!diValidSlug(body.id)) return null;
    return { type: 'view', id: body.id };
  }
  if (t === 'link_search') {
    if (!DI_STORES[body.store]) return null;
    if (body.matched != null && !diValidSlug(body.matched)) return null;
    return { type: 'link_search', store: body.store, matched: body.matched || null };
  }
  return null;
}

// مفتاح مستند الساعة (UTC) — R2: كل ساعة لها 8 أجزاء
// (di:day:YYYY-MM-DD:HH:s0..s7) يختار الحدث أحدها عشوائيًا. هذا يقسّم
// احتمال فقدان التزامن (قراءة-تعديل-كتابة) على 8، ويرفع حد الكتابة
// لنفس المفتاح (1/ثانية) إلى 8/ثانية فعليًا للساعة الواحدة.
// الفقد لا يُلغى تمامًا — انظر ROUND2.md §1.
function diHourKey(d) {
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, '0');
  const day = String(d.getUTCDate()).padStart(2, '0');
  const hh = String(d.getUTCHours()).padStart(2, '0');
  return DI_PREFIX + y + '-' + m + '-' + day + ':' + hh;
}
function diShardKey(d) {
  return diHourKey(d) + ':s' + Math.floor(Math.random() * DI_SHARDS);
}

/* تاريخ القاهرة (Africa/Cairo) للحظة UTC — Intl يتولى التوقيت الصيفي
   تلقائيًا (مصر +2 شتاءً / +3 صيفًا). الصيغة en-CA تعطي YYYY-MM-DD. */
const diCairoFmt = new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo', year: 'numeric', month: '2-digit', day: '2-digit' });
function diCairoDate(d) { return diCairoFmt.format(d); }

function diEmptyDoc() {
  return { v: 2, searches: {}, shown: {}, liveShown: {}, liveStore: {}, clicksStore: {}, clicksProduct: {}, views: {}, linkSearch: {} };
}

function diBump(obj, key, n) {
  obj[key] = (obj[key] || 0) + (n || 1);
}

async function diRecord(env, evt) {
  const kv = env.ANALYTICS_KV;
  const key = diShardKey(new Date());
  let doc = await kv.get(key, 'json');
  if (!doc || typeof doc !== 'object') doc = diEmptyDoc();
  if (evt.type === 'search') {
    // نص البحث الشخصي لا يُحفظ إطلاقًا (يُحتسب في عدّاد المراقبة فقط).
    if (!evt.personal && evt.q) diBump(doc.searches, evt.q);
    // منع تكرار احتساب نفس المنتج في نفس البحث (R2): المنتج الظاهر
    // محليًا ومباشرًا في نفس الحدث يُحتسب مرة واحدة في مكوّن الظهور
    // (n — وهو ما تدخله المعادلة)، مع حفظ التفكيك (local/live) وحالة
    // كل متجر. عدّادات tracked والمتاجر هي عدّادات ظهور (قد تتجاوز n
    // إن ظهر المنتج محليًا ومباشرًا معًا) — وليست عدّادات منتجات.
    const seen = new Set();
    const newShown = (id) => {
      const e = doc.shown[id] || (doc.shown[id] = { n: 0, local: 0, live: 0, tracked: 0, buy: 0, noonShown: 0, noonTracked: 0, jumiaShown: 0, jumiaTracked: 0 });
      if (!seen.has(id)) { seen.add(id); e.n++; }
      return e;
    };
    for (const s of evt.shown) {
      const e = newShown(s.id);
      e.local++;
      if (s.tracked) e.tracked++;
      if (s.verdict === 'buy') e.buy++;
      if (s.stores) {
        if (s.stores.noon === 1) { e.noonShown++; e.noonTracked++; }
        else if (s.stores.noon === 0) { e.noonShown++; }
        if (s.stores.jumia === 1) { e.jumiaShown++; e.jumiaTracked++; }
        else if (s.stores.jumia === 0) { e.jumiaShown++; }
      }
    }
    for (const s of evt.liveShown) {
      if (!s.id) {
        // نتيجة مباشرة بلا مطابقة كتالوج: اهتمام على مستوى المتجر فقط.
        diBump(doc.liveStore, s.store);
        continue;
      }
      const e = newShown(s.id);
      e.live++;
      if (s.tracked) e.tracked++;
      // لقطة المتجر للظهور المباشر: الكرت المباشر متجر واحد.
      if (s.store === 'noon') { e.noonShown++; if (s.tracked) e.noonTracked++; }
      else if (s.store === 'jumia') { e.jumiaShown++; if (s.tracked) e.jumiaTracked++; }
      const k = s.store + ':' + s.id;
      const le = doc.liveShown[k] || (doc.liveShown[k] = { n: 0, tracked: 0 });
      le.n++; if (s.tracked) le.tracked++;
    }
  } else if (evt.type === 'click') {
    diBump(doc.clicksStore, evt.store);
    if (evt.id) diBump(doc.clicksProduct, evt.store + ':' + evt.id);
  } else if (evt.type === 'view') {
    diBump(doc.views, evt.id);
  } else if (evt.type === 'link_search') {
    diBump(doc.linkSearch, evt.store);
    if (evt.matched) diBump(doc.linkSearch, 'matched');
  }
  await kv.put(key, JSON.stringify(doc), { expirationTtl: DI_TTL_SECONDS });
}

/* قراءة جماعية (R3 — Cloudflare KV bulk reads، أبريل 2025):
   kv.get(arrayOfKeys, 'json') يقرأ حتى 100 مفتاح في عملية KV واحدة
   (المصدر الرسمي: kv/api/read-key-value-pairs، محدَّثة 2026-12-01:
   «get(keys) — Max: 100 keys» و«bulk read operations ... count as a
   single operation against the 1,000 operation limit»). تُرجع Map من
   المفتاح إلى القيمة المحلَّلة (أو null للمفتاح الغائب). كل مفتاح داخل
   الدفعة ما زال يُحسب قراءة ضمن حد الـ 100K قراءة/يوم — الدفعات
   توفر عمليات الاستدعاء لا القراءات. تُجمع كل دفعة فور قراءتها
   (ذاكرة قصوى = دفعة واحدة ≈ 100 مستند) بدل تجميع كل النافذة.
   Miniflare يدعمها منذ 4.20250321.1 (PR #8623) — اختبار wrangler
   المحلي يغطيها. تجاوز 100 مفتاح في دفعة واحدة يرد 400 من KV. */
async function diBulkGetDocs(kv, keys) {
  const out = new Map();
  for (let i = 0; i < keys.length; i += DI_BULK_GET_MAX_KEYS) {
    const chunk = keys.slice(i, i + DI_BULK_GET_MAX_KEYS);
    const m = await kv.get(chunk, 'json');
    if (m && typeof m.entries === 'function') {
      for (const [k, v] of m.entries()) out.set(k, v);
    } else if (m && typeof m === 'object') {
      for (const k of chunk) out.set(k, m[k] == null ? null : m[k]);
    } else {
      throw new Error('bulk get returned unexpected type');
    }
  }
  return out;
}

async function diStats(env, days) {
  // النافذة = آخر N أيام بتوقيت القاهرة. يوم القاهرة يبدأ 22:00 UTC
  // (شتاءً، +2) أو 21:00 UTC (صيفًا، +3)، فيوم قاهرة واحد يمتد على
  // يومي UTC — لذلك نجمع كل مستند ساعة حسب تاريخ القاهرة الخاص به،
  // لا حسب تاريخ UTC. السرد يتم ببادئة كل يوم UTC على حدة (كل يوم
  // ≤ 24×8 = 192 مفتاحًا، أي استدعاء list واحد) بدل سرد كل البادئة
  // (90 يومًا × 24 × 8 ≈ 17 ألف مفتاح). كل list يُحتسب ضمن حد
  // الـ 1000 سرد/يوم في الخطة المجانية — انظر TESTS_R2.md.
  // R3 — القراءة على مرحلتين: (1) جمع أسماء المفاتيح فقط من السرد،
  // (2) قراءة جماعية بدفعات 100 عبر diBulkGetDocs. نافذة 30 يومًا
  // كاملة ≈ 31 list + 58 دفعة جماعية + 1 قراءة ops = ~90 عملية،
  // بدل ~5,800 عملية في R2 (31 list + حتى 5,760 get منفصل) — فوق
  // حد الـ 1,000 عملية/استدعاء. لا rollup ولا cron ولا كتابة إضافية.
  const now = new Date();
  const wantedCairo = new Set();
  for (let i = 0; i < days; i++) {
    wantedCairo.add(diCairoDate(new Date(now.getTime() - i * 86400000)));
  }
  const utcDates = new Set();
  for (let i = 0; i <= days; i++) {
    utcDates.add(new Date(now.getTime() - i * 86400000).toISOString().slice(0, 10));
  }
  const kv = env.ANALYTICS_KV;
  const totals = { searchEvents: 0, views: 0, clicksStore: { noon: 0, jumia: 0, amazon: 0 }, linkSearch: { noon: 0, jumia: 0, amazon: 0, matched: 0 } };
  const searches = {}, shown = {}, liveShown = {}, liveStore = {}, clicksProduct = {}, views = {};
  const perDay = {};
  let listCalls = 0;
  const keyRe = /^di:day:(\d{4}-\d{2}-\d{2}):(\d{2})(?::s\d+)?$/;
  const names = [];
  for (const d of [...utcDates].sort()) {
    let cursor = undefined;
    let pages = 0;
    do {
      const listed = await kv.list({ prefix: DI_PREFIX + d, limit: 1000, cursor });
      listCalls++;
      for (const k of listed.keys) {
        const m = k.name.match(keyRe);
        if (!m) continue;
        const hourStart = new Date(m[1] + 'T' + m[2] + ':00:00.000Z');
        const cairoDay = diCairoDate(hourStart);
        if (!wantedCairo.has(cairoDay)) continue;
        names.push({ name: k.name, cairoDay });
      }
      cursor = listed.list_complete ? undefined : listed.cursor;
      pages++;
    } while (cursor && pages < 2);
  }
  // سقف دفاعي (R3): لو كبرت الأجزاء يومًا ما (مثلًا DI_SHARDS=128 ←
  // حتى 92,160 مفتاحًا ← 922 دفعة)، يرفض الاستدعاء نظيفًا بـ
  // stats_too_large بدل الفشل في منتصف القراءة عند حد العمليات.
  // بالقيم الحالية السقف لا يُبلغ أبدًا (30 يومًا ≈ 90 عملية).
  const bulkCalls = Math.ceil(names.length / DI_BULK_GET_MAX_KEYS);
  const kvOps = listCalls + bulkCalls + 1; // +1 = قراءة مستندات ops الجماعية في diReadOps
  if (kvOps > DI_STATS_OPS_BUDGET) throw new Error('stats_too_large');
  for (let i = 0; i < names.length; i += DI_BULK_GET_MAX_KEYS) {
    const slice = names.slice(i, i + DI_BULK_GET_MAX_KEYS);
    const docs = await diBulkGetDocs(kv, slice.map((n) => n.name));
    for (const nm of slice) {
      const doc = docs.get(nm.name);
      if (!doc || typeof doc !== 'object') continue;
      const day = perDay[nm.cairoDay] || (perDay[nm.cairoDay] = { date: nm.cairoDay, searches: 0, clicks: 0, views: 0 });
      let daySearches = 0, dayClicks = 0, dayViews = 0;
      for (const [q, n] of Object.entries(doc.searches || {})) { searches[q] = (searches[q] || 0) + n; daySearches += n; }
      for (const [id, e] of Object.entries(doc.shown || {})) {
        const t = shown[id] || (shown[id] = { n: 0, local: 0, live: 0, tracked: 0, buy: 0, noonShown: 0, noonTracked: 0, jumiaShown: 0, jumiaTracked: 0 });
        t.n += e.n || 0; t.local += e.local || 0; t.live += e.live || 0; t.tracked += e.tracked || 0; t.buy += e.buy || 0;
        t.noonShown += e.noonShown || 0; t.noonTracked += e.noonTracked || 0;
        t.jumiaShown += e.jumiaShown || 0; t.jumiaTracked += e.jumiaTracked || 0;
      }
      for (const [kk, e] of Object.entries(doc.liveShown || {})) {
        const t = liveShown[kk] || (liveShown[kk] = { n: 0, tracked: 0 });
        t.n += e.n || 0; t.tracked += e.tracked || 0;
      }
      for (const [s, n] of Object.entries(doc.liveStore || {})) {
        if (liveStore[s] == null) liveStore[s] = 0;
        liveStore[s] += n;
      }
      for (const [s, n] of Object.entries(doc.clicksStore || {})) {
        if (totals.clicksStore[s] != null) totals.clicksStore[s] += n;
        dayClicks += n;
      }
      for (const [kk, n] of Object.entries(doc.clicksProduct || {})) { clicksProduct[kk] = (clicksProduct[kk] || 0) + n; }
      for (const [id, n] of Object.entries(doc.views || {})) { views[id] = (views[id] || 0) + n; dayViews += n; }
      for (const [s, n] of Object.entries(doc.linkSearch || {})) {
        if (totals.linkSearch[s] != null) totals.linkSearch[s] += n;
      }
      totals.searchEvents += daySearches; totals.views += dayViews;
      day.searches += daySearches; day.clicks += dayClicks; day.views += dayViews;
    }
  }
  // الخصوصية (R2): نص بحث لا يُعرض إلا إن تكرر 3 مرات فأكثر في النافذة.
  const topSearches = Object.entries(searches)
    .filter(([, n]) => n >= DI_TOP_SEARCHES_MIN)
    .sort((a, b) => b[1] - a[1]).slice(0, 100)
    .map(([q, n]) => ({ q, n }));
  const sortedDays = [...wantedCairo].sort();
  return {
    ok: true,
    days,
    timezone: 'Africa/Cairo',
    from: sortedDays[0] || null,
    to: sortedDays[sortedDays.length - 1] || null,
    totals,
    topSearches,
    topShown: shown,
    topLiveShown: liveShown,
    topLiveStore: liveStore,
    topClicksProduct: clicksProduct,
    topViews: views,
    perDay: Object.values(perDay).sort((a, b) => (a.date < b.date ? -1 : 1)),
    listCalls,
    bulkCalls,
    keysRead: names.length,
    kvOps, // مجموع عمليات KV في هذا الاستدعاء (list + bulk + قراءة ops) — يجب أن يبقى < 1,000
  };
}

// --- مراقبة بلا IP (R2) ---
// عدّادات في ذاكرة الـ isolate فقط (تُفقد إن أُزيل الـ isolate من الذاكرة
// قبل الحفظ — أرقام تقريبية للمراقبة، لا محاسبة دقيقة). تُحفظ في
// di:ops:<UTC date> كل 10 دقائق كحد أقصى، وفقط عند وجود تغيير.
// لا يُخزَّن IP خام ولا أي تجزئة له: الحد عام (60 حدثًا/دقيقة لكل
// isolate) — المقايضة: فيض موزع على isolates كثيرة قد يمر، لكن العدّادات
// تكشفه، ومفتاح الإيقاف di:kill يوقفه فورًا.
const diOps = { recorded: 0, rejected: 0, invalidJson: 0, tooLarge: 0, rateLimited: 0, kvErrors: 0, personalDropped: 0 };
let diOpsLastFlush = 0;
let diOpsDirty = false;
let diRateWindowStart = 0;
let diRateCount = 0;
let diKillCheckedAt = 0;
let diKillOn = false;

function diOpsBump(field) { diOps[field] = (diOps[field] || 0) + 1; diOpsDirty = true; }

function diCheckRate() {
  const now = Date.now();
  if (now - diRateWindowStart >= 60000) { diRateWindowStart = now; diRateCount = 0; }
  if (diRateCount >= DI_RATE_LIMIT_PER_MINUTE) return false;
  diRateCount++;
  return true;
}

/* مفتاح الإيقاف: يُفحص مرة كل 60 ثانية كحد أقصى لكل isolate (قراءة KV
   واحدة/دقيقة بدل قراءة مع كل حدث). يضبطه المالك بوضع المفتاح di:kill
   في ANALYTICS_KV (أي قيمة)، ويزيله للاستئناف. */
async function diKillSwitchOn(env) {
  const now = Date.now();
  if (now - diKillCheckedAt < 60000) return diKillOn;
  diKillCheckedAt = now;
  try { diKillOn = (await env.ANALYTICS_KV.get(DI_KILL_KEY)) !== null; } catch (e) { diKillOn = false; }
  return diKillOn;
}

async function diFlushOps(env) {
  if (!diOpsDirty) return;
  const now = Date.now();
  if (now - diOpsLastFlush < DI_OPS_FLUSH_MS) return;
  diOpsLastFlush = now;
  const kv = env.ANALYTICS_KV;
  if (!kv) return;
  const snap = { ...diOps };
  for (const f of Object.keys(diOps)) diOps[f] = 0;
  diOpsDirty = false;
  try {
    const key = DI_OPS_PREFIX + new Date().toISOString().slice(0, 10);
    const doc = (await kv.get(key, 'json')) || {};
    for (const f of Object.keys(snap)) doc[f] = (doc[f] || 0) + snap[f];
    doc.updatedAt = new Date().toISOString();
    await kv.put(key, JSON.stringify(doc), { expirationTtl: DI_TTL_SECONDS });
  } catch (e) {
    // فشل الحفظ: أعد العدّادات للذاكرة لتُحاوَل مرة أخرى — المراقبة
    // لا تكسر التسجيل أبدًا.
    for (const f of Object.keys(snap)) diOps[f] += snap[f];
    diOpsDirty = true;
  }
}

/* قراءة عدّادات المراقبة لنافذة الأيام (للعرض في /stats — قسم الإدارة).
   R3: قراءة جماعية واحدة (حتى 30 مفتاحًا = عملية واحدة) بدل get
   منفصل لكل يوم — توفر حتى 29 عملية في استدعاء /stats لنافذة 30 يومًا. */
async function diReadOps(env, days) {
  const kv = env.ANALYTICS_KV;
  const out = { recorded: 0, rejected: 0, invalidJson: 0, tooLarge: 0, rateLimited: 0, kvErrors: 0, personalDropped: 0 };
  if (!kv) return out;
  const now = new Date();
  const keys = [];
  for (let i = 0; i < days; i++) {
    keys.push(DI_OPS_PREFIX + new Date(now.getTime() - i * 86400000).toISOString().slice(0, 10));
  }
  let docs = null;
  try { docs = await diBulkGetDocs(kv, keys); } catch (e) { /* فشل القراءة — أعد أصفارًا؛ لا تكسر /stats */ }
  if (!docs) return out;
  for (const doc of docs.values()) {
    if (!doc) continue;
    for (const f of Object.keys(out)) out[f] += doc[f] || 0;
  }
  return out;
}

/* مصادقة /stats (R2): Bearer STATS_TOKEN. المقارنة بـ !== ليست
   ثابتة الزمن — مقبول هنا (رمز عالي الإنتروبيا، والهجوم الزمني عبر
   الشبكة ضد Workers غير عملي)؛ يُذكر كقيد في ROUND2.md. */
function diStatsAuthorized(request, env) {
  if (!env.STATS_TOKEN) return 'not_configured';
  const auth = (request.headers.get('Authorization') || '').replace(/^Bearer\s+/i, '');
  if (!auth || auth !== env.STATS_TOKEN) return 'unauthorized';
  return 'ok';
}
// --- DEMAND INTEL END ---

// Extract every <script type="application/ld+json"> block and return parsed objects.
function jsonLdBlocks(html) {
  const out = [];
  const re = /<script[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi;
  let m;
  while ((m = re.exec(html)) !== null) {
    try { out.push(JSON.parse(m[1].trim())); } catch (e) { /* skip bad block */ }
  }
  return out;
}

function itemsFromJsonLd(blocks) {
  for (const b of blocks) {
    const arr = Array.isArray(b) ? b : [b];
    for (const node of arr) {
      if (node && node['@type'] === 'ItemList' && Array.isArray(node.itemListElement)) {
        return node.itemListElement.map((el) => el.item || el).filter(Boolean);
      }
    }
  }
  return [];
}

function toResult(store, it) {
  const offers = it.offers || {};
  const price = Number(offers.price);
  if (!price || !it.url) return null;
  return {
    store,
    name: (it.name || '').trim(),
    price,
    oldPrice: null,
    currency: offers.priceCurrency || 'EGP',
    url: it.url.startsWith('http') ? it.url : 'https://www.' + store + '.com' + it.url,
    image: (it.image && (Array.isArray(it.image) ? it.image[0] : it.image)) || null,
    inStock: /InStock/i.test(offers.availability || ''),
    buyUrl: null, // filled by caller (deep link for Jumia, direct URL otherwise)
  };
}

async function fetchHtml(url, ms = 8000, ua = UA, lang = 'ar-EG,ar;q=0.9,en;q=0.8') {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  try {
    const r = await fetch(url, {
      signal: ctrl.signal,
      headers: { 'User-Agent': ua, 'Accept': 'text/html,application/xhtml+xml', 'Accept-Language': lang },
      redirect: 'follow',
    });
    if (!r.ok) return { ok: false, status: r.status };
    let html = await r.text();
    let finalUrl = r.url || url;
    // Amazon bot-check: a meta refresh to a bm-verify URL. Follow it once
    // with the stub's cookies; if the follow-up is another challenge, give up.
    const refresh = html.match(/<meta[^>]*http-equiv=["']refresh["'][^>]*content=["']\d+;\s*URL='([^']+)'["']/i);
    if (refresh) {
      const target = new URL(refresh[1], url).href;
      const setCookies = (typeof r.headers.getSetCookie === 'function' ? r.headers.getSetCookie() : [r.headers.get('set-cookie') || '']).filter(Boolean);
      const cookie = setCookies.map((c) => c.split(';')[0]).join('; ');
      const r2 = await fetch(target, {
        signal: ctrl.signal,
        headers: { 'User-Agent': ua, 'Accept': 'text/html,application/xhtml+xml', 'Accept-Language': lang, ...(cookie ? { Cookie: cookie } : {}) },
        redirect: 'follow',
      });
      if (!r2.ok) return { ok: false, status: r2.status };
      html = await r2.text();
      finalUrl = r2.url || target;
    }
    return { ok: true, html, url: finalUrl };
  } catch (e) {
    return { ok: false, status: 0, error: String(e && e.name || e) };
  } finally {
    clearTimeout(t);
  }
}

// Jumia search pages carry NO Product JSON-LD (their only ld+json block is
// an @graph of CollectionPage/BreadcrumbList/Organization — verified
// 2026-12-06), so parse the server-rendered product cards instead:
// <article class="prd ..."> with <a class="core" href="/<slug>-<tail>.html">,
// <h3 class="name">, <div class="prc ...">EGP 12,599.00</div> and an
// eg.jumia.is image. The price regex is currency-label agnostic (works for
// "EGP 12,599.00" and "12,599.00 جنيه") so either locale parses.
function jumiaSearchResults(html) {
  const out = [];
  const seen = new Set();
  const cards = html.split('<article class="prd');
  for (let i = 1; i < cards.length; i++) {
    const card = cards[i];
    const hrefM = card.match(/href="(\/[^"]*?\.html[^"]*)"\s+class="core"/) || card.match(/href="(\/[^"]*?\.html[^"]*)"/);
    const nameM = card.match(/<h3 class="name">([^<]+)<\/h3>/);
    const priceM = card.match(/<div class="prc[^"]*">[^<]*?([\d,]+(?:\.\d{1,2})?)[^<]*<\/div>/);
    const oldM = card.match(/<div class="old">[^<]*?([\d,]+(?:\.\d{1,2})?)[^<]*<\/div>/);
    const imgM = card.match(/data-src="(https:\/\/eg\.jumia\.is\/[^"]+)"/);
    if (!hrefM || !nameM || !priceM) continue;
    const price = Number(priceM[1].replace(/,/g, ''));
    if (!price) continue;
    const url = 'https://www.jumia.com.eg' + hrefM[1].replace(/&amp;/g, '&');
    if (seen.has(url)) continue;
    seen.add(url);
    out.push({
      store: 'jumia',
      name: nameM[1].replace(/&amp;/g, '&').trim(),
      price,
      oldPrice: oldM ? Number(oldM[1].replace(/,/g, '')) || null : null,
      currency: 'EGP',
      url,
      image: imgM ? imgM[1].replace(/&amp;/g, '&') : null,
      inStock: true,
      buyUrl: null, // filled by caller (deep link only — see searchJumia)
    });
  }
  return out;
}

async function searchJumia(q, debug) {
  // Non-/ar/ catalog: English product names (match the catalog) and "EGP"
  // prices. Fetched with the bot UA + English language (see BOT_UA) — a
  // browser UA gets the Cloudflare challenge here, and Arabic headers make
  // Jumia redirect product pages to /ar/ (Arabic names, harder to match).
  const url = 'https://www.jumia.com.eg/catalog/?q=' + encodeURIComponent(q);
  const res = await fetchHtml(url, 8000, BOT_UA, 'en-US,en;q=0.9');
  if (!res.ok) return { store: 'jumia', ok: false, status: res.status, searchUrl: url, results: [] };
  const items = jumiaSearchResults(res.html);
  // buyUrl is the harvested jmia.io deep link when we have one, else null.
  // Untracked results are NOT dropped here — the /search handler applies
  // the "serve Noon" rule (keep only if pricier than Noon's lowest) before
  // anything reaches the client, so a customer can never buy untracked.
  const out = { store: 'jumia', ok: true, searchUrl: url, results: items.map((r) => {
    r.buyUrl = deepLinkFor(r.url);
    return r;
  }).slice(0, 12) };
  if (debug) out.diag = { html_len: res.html.length, cards: (res.html.match(/<article class="prd/g) || []).length, parsed: items.length };
  return out;
}

// The product card for a code: from its first href occurrence outside <script>
// up to the next card's link class. Prices and images live inside that slice.
function cardWindow(html, code) {
  let from = 0;
  while (true) {
    const idx = html.indexOf(code, from);
    if (idx < 0) return null;
    from = idx + code.length;
    const openScript = html.lastIndexOf('<script', idx);
    const closeScript = html.lastIndexOf('</script>', idx);
    if (openScript > closeScript) continue;
    const nextCard = html.indexOf('_productBoxLink_', idx + 300);
    return html.slice(idx, nextCard > 0 ? nextCard : idx + 80000);
  }
}

function priceNear(html, code) {
  const win = cardWindow(html, code);
  if (!win) return null;
  const m = win.match(/"salePrice"\s*:\s*"?([\d.]+)"?|"price"\s*:\s*"?([\d.]+)"?|EGP(?:<[^>]*>|\s)*([\d,]+(?:\.\d{1,2})?)|([\d,]+(?:\.\d{1,2})?)\s*EGP/);
  if (!m) return null;
  const v = Number((m[1] || m[2] || m[3] || m[4] || '').replace(/,/g, ''));
  return v > 0 ? v : null;
}

function imageNear(html, code) {
  const win = cardWindow(html, code);
  if (!win) return null;
  const m = win.match(/https:\/\/f\.nooncdn\.com\/[^"'\s)]+?\.(?:jpg|jpeg|png|webp)/);
  return m ? m[0] : null;
}

async function searchNoon(q, debug) {
  const url = 'https://www.noon.com/egypt-en/search/?q=' + encodeURIComponent(q);
  const res = await fetchHtml(url);
  if (!res.ok) return { store: 'noon', ok: false, status: res.status, searchUrl: url, results: [] };
  const blocks = jsonLdBlocks(res.html);
  const items = itemsFromJsonLd(blocks);
  const results = [];
  for (const it of items) {
    if (!it.url || !it.name) continue;
    const code = ((it.url.match(/\/([A-Za-z0-9]{8,})\/p\//) || [])[1]) || null;
    const price = code ? priceNear(res.html, code) : null;
    if (!price) continue;
    results.push({
      store: 'noon',
      name: it.name.trim(),
      price,
      oldPrice: null,
      currency: 'EGP',
      url: it.url,
      image: code ? imageNear(res.html, code) : null,
      inStock: it.isBuyable !== false,
      buyUrl: withNoonUtm(it.url), // affiliate-tagged: product URL + partner UTM (verified constant 2026-12-05)
    });
    if (results.length >= 12) break;
  }
  const out = { store: 'noon', ok: true, searchUrl: url, results };
  if (debug) {
    const il = blocks.find((b) => b && b['@type'] === 'ItemList');
    const sample = il && Array.isArray(il.itemListElement) ? JSON.stringify(il.itemListElement.slice(0, 2)).slice(0, 600) : null;
    let cardSample = null;
    let cardCtx = null;
    let occTotal = 0;
    let occOutside = 0;
    const first = il && Array.isArray(il.itemListElement) && il.itemListElement[0] ? il.itemListElement[0] : null;
    const code0 = first && first.url ? ((first.url.match(/\/([A-Za-z0-9]{8,})\/p\//) || [])[1]) : null;
    if (code0) {
      let from = 0;
      while (true) {
        const idx = res.html.indexOf(code0, from);
        if (idx < 0) break;
        occTotal++;
        from = idx + code0.length;
        const openScript = res.html.lastIndexOf('<script', idx);
        const closeScript = res.html.lastIndexOf('</script>', idx);
        if (!(openScript > closeScript)) {
          occOutside++;
          if (!cardSample) cardSample = res.html.slice(idx, idx + 900);
          if (!cardCtx) {
            const egpIdx = res.html.indexOf('EGP', idx);
            const spIdx = res.html.search(/"salePrice"\s*:/);
            const prIdx = res.html.indexOf('"price":', idx);
            const nextCard = res.html.indexOf('_productBoxLink_', idx + 10);
            cardCtx = {
              egp_ctx: egpIdx >= 0 ? res.html.slice(Math.max(idx, egpIdx - 60), egpIdx + 120) : null,
              saleprice_ctx: spIdx >= 0 ? res.html.slice(Math.max(idx, spIdx - 40), spIdx + 120) : null,
              price_ctx: prIdx >= 0 ? res.html.slice(Math.max(idx, prIdx - 40), prIdx + 120) : null,
              next_card_at: nextCard >= 0 ? nextCard - idx : null,
            };
          }
        }
      }
    }
    out.diag = { html_len: res.html.length, ld_blocks: blocks.length, ld_types: blocks.map((b) => Array.isArray(b) ? b.map((x) => x && x['@type']) : (b && b['@type'])), itemlist_len: il && Array.isArray(il.itemListElement) ? il.itemListElement.length : 0, itemlist_sample: sample, code0, occ_total: occTotal, occ_outside_script: occOutside, card_sample: cardSample, card_ctx: cardCtx, has_next_data: res.html.includes('__NEXT_DATA__'), has_preloaded: res.html.includes('__PRELOADED_STATE__') };
  }
  return out;
}

// Amazon: results are <div data-asin="B0..."> blocks; the price lives in the
// .a-offscreen span (EGP ...), the title in the product image alt, the image
// in img.s-image. Buy URL carries our Associates tag.
async function searchAmazon(q, debug) {
  const url = 'https://www.amazon.eg/s?k=' + encodeURIComponent(q);
  const res = await fetchHtml(url, 4000); // short timeout: Amazon throttles the edge (503) and must not slow the whole search
  if (!res.ok) return { store: 'amazon', ok: false, status: res.status, searchUrl: url, results: [] };
  const html = res.html;
  const chunks = html.split('data-asin="').slice(1);
  const results = [];
  for (const ch of chunks) {
    const asinM = ch.match(/^(B[A-Z0-9]{9})/);
    if (!asinM) continue;
    const asin = asinM[1];
    const seg = ch;
    const imgTag = seg.match(/<img[^>]*class="s-image"[^>]*>/);
    const altM = imgTag ? imgTag[0].match(/alt="([^"]+)"/) : null;
    const titleM = altM || seg.match(/<span class="a-size-base-plus[^"]*"[^>]*>([^<]+)</) || seg.match(/<span class="a-size-medium[^"]*"[^>]*>([^<]+)</);
    const priceM = seg.match(/<span class="a-offscreen">([^<]*EGP[^<]*)<\/span>/);
    if (!titleM || !priceM) continue;
    const price = Number(priceM[1].replace(/[^0-9.]/g, ''));
    if (!price) continue;
    const srcM = imgTag ? (imgTag[0].match(/src="(https:[^"]+)"/) || imgTag[0].match(/data-src="(https:[^"]+)"/)) : null;
    results.push({
      store: 'amazon',
      name: titleM[1].trim(),
      price,
      oldPrice: null,
      currency: 'EGP',
      url: 'https://www.amazon.eg/dp/' + asin,
      image: srcM ? srcM[1] : null,
      inStock: true,
      buyUrl: 'https://www.amazon.eg/dp/' + asin + '?tag=ishtryemta-20',
    });
    if (results.length >= 12) break;
  }
  const out = { store: 'amazon', ok: true, searchUrl: url, results };
  if (debug) {
    let first = null;
    for (const ch of chunks) {
      const asinM = ch.match(/^(B[A-Z0-9]{9})/);
      if (!asinM) continue;
      const seg = ch.slice(0, 20000);
      const imgTag = seg.match(/<img[^>]*class="s-image"[^>]*>/);
      const egpIdx = seg.indexOf('EGP');
      first = {
        asin: asinM[1],
        has_img_tag: !!imgTag,
        img_tag_sample: imgTag ? imgTag[0].slice(0, 300) : null,
        alt_found: imgTag ? !!imgTag[0].match(/alt="([^"]+)"/) : false,
        egp_at: egpIdx,
        egp_ctx: egpIdx >= 0 ? seg.slice(Math.max(0, egpIdx - 120), egpIdx + 120) : null,
        offscreen_ctx: (() => { const m = seg.match(/<span class="a-offscreen">/); return m ? seg.slice(m.index, m.index + 120) : null; })(),
      };
      break;
    }
    out.diag = { html_len: html.length, asin_chunks: chunks.length, has_captcha: /captcha/i.test(html), head: chunks.length === 0 ? html.slice(0, 800) : null, first };
  }
  return out;
}

// --- RESOLVE-LINK BEGIN ---
// GET /resolve-link?url=<product URL> — "ابحث بالرابط" (2026-12-05): a customer
// pastes a product link (Noon/Jumia/Amazon), we fetch the page server-side
// and return the product's store, name, price and image. Only known store
// hosts are allowed — this is NOT an open proxy. The homepage matches the
// result against the catalog and attaches the right affiliate link.
const RESOLVE_HOSTS = {
  'noon.com': 'noon',
  'jumia.com.eg': 'jumia',
  'jumia.com': 'jumia',
  'jmia.io': 'jumia',
  'amazon.eg': 'amazon',
  'amazon.com': 'amazon',
  'amzn.to': 'amazon',
};
function resolveStore(host) {
  host = (host || '').toLowerCase().replace(/^www\./, '');
  for (const [h, s] of Object.entries(RESOLVE_HOSTS)) {
    if (host === h || host.endsWith('.' + h)) return s;
  }
  return null;
}
function metaContent(html, prop) {
  const re1 = new RegExp('<meta[^>]*(?:property|name)=["\']' + prop + '["\'][^>]*content=["\']([^"\']+)["\']', 'i');
  const m1 = html.match(re1);
  if (m1) return m1[1];
  const re2 = new RegExp('<meta[^>]*content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']' + prop + '["\']', 'i');
  const m2 = html.match(re2);
  return m2 ? m2[1] : null;
}
function cleanTitle(t) {
  if (!t) return null;
  const out = t.replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#39;/g, "'")
    .replace(/\s*[|\-–—:]\s*(Noon|Jumia|Amazon|جوميا|أمازون|نون|Buy\s+Online)[^|\-–—]*$/i, '')
    .replace(/\s+/g, ' ').trim();
  return out || null;
}
function priceFromText(s) {
  if (s == null) return null;
  const m = String(s).match(/([\d,]+(?:\.\d{1,2})?)/);
  if (!m) return null;
  const v = Number(m[1].replace(/,/g, ''));
  return v > 0 ? v : null;
}

// Noon product code from a Noon product/search URL (worker-side copy of the
// code extraction searchNoon uses inline).
function noonCodeFromUrl(url) {
  const m = String(url || '').match(/\/([A-Za-z0-9]{8,})\/p\//);
  return m ? m[1] : null;
}
// Amazon sometimes serves a stub/bot-check page whose title is just the
// store name ("Amazon.eg") — that is not a product. Treat it as a failed
// fetch so the client shows the honest "couldn't read the link" message.
function isStubName(name) {
  const n = String(name || '').trim().toLowerCase();
  return !n || n.length < 8 || /^(amazon(\.eg|\.com)?|noon(\.com)?|jumia(\.com(\.eg)?)?)$/.test(n);
}
function titleCaseSlug(s) {
  return String(s || '').split(/\s+/).map((w) => (/[0-9]/.test(w) ? w : w.charAt(0).toUpperCase() + w.slice(1))).join(' ');
}
// Product name from the URL slug (Noon/Jumia slugs carry the full name).
// Noon: the segment before /<CODE>/p/. Jumia: the .html segment minus the tail.
function slugToName(u, store) {
  const parts = u.pathname.split('/').filter(Boolean);
  if (store === 'noon') {
    const ci = parts.findIndex((p) => /^[A-Z0-9]{10,}$/.test(p));
    if (ci > 0) return titleCaseSlug(parts[ci - 1].replace(/[-_]+/g, ' '));
    return null;
  }
  if (store === 'jumia') {
    const last = parts[parts.length - 1] || '';
    const m = last.match(/^(.+?)(?:-(mpg\d+|\d{6,}))?\.html$/);
    if (!m) return null;
    return titleCaseSlug(m[1].replace(/[-_]+/g, ' '));
  }
  return null; // Amazon /dp/ASIN URLs carry no name in the slug.
}
function slugQuery(name) {
  return String(name || '').split(/\s+/).slice(0, 8).join(' ');
}
// Pick the Noon search result for a pasted link: same product code first,
// else the best name-token overlap (>= 0.5).
function pickNoonResult(results, code, slugName) {
  if (code) {
    const same = results.find((r) => noonCodeFromUrl(r.buyUrl) === code);
    if (same) return same;
  }
  if (!slugName) return null;
  const toks = slugName.toLowerCase().split(/[\s\-–—\/().,]+/).filter((t) => t.length > 1);
  if (toks.length < 2) return null;
  let best = null, bestScore = 0;
  for (const r of results) {
    const hay = String(r.name || '').toLowerCase().split(/[\s\-–—\/().,]+/).filter(Boolean);
    let hit = 0;
    for (const t of toks) if (hay.some((h) => h.indexOf(t) === 0 || t.indexOf(h) === 0)) hit++;
    const score = hit / toks.length;
    if (score > bestScore) { bestScore = score; best = r; }
  }
  return bestScore >= 0.5 ? best : null;
}
// Parse a fetched product page (JSON-LD Product -> Open Graph -> <title>,
// with Noon card-price and Amazon offscreen-price fallbacks).
function parseProductPage(html, finalUrl, pastedUrl, store) {
  let name = null, price = null, image = null;
  // Jumia product pages nest the Product node inside an @graph array
  // ([Product, ItemPage, BreadcrumbList, Organization]) — flatten @graph
  // members so the Product node is found (verified 2026-12-06).
  const flatNodes = [];
  for (const b of jsonLdBlocks(html)) {
    const arr = Array.isArray(b) ? b : [b];
    for (const node of arr) {
      if (node && Array.isArray(node['@graph'])) flatNodes.push(...node['@graph']);
      else flatNodes.push(node);
    }
  }
  for (const node of flatNodes) {
      if (!node || typeof node !== 'object') continue;
      const type = node['@type'];
      if (type !== 'Product' && !(Array.isArray(type) && type.includes('Product'))) continue;
      if (!name && node.name) name = String(node.name).trim();
      const off = node.offers;
      const off0 = Array.isArray(off) ? off[0] : off;
      if (!price && off0 && off0.price != null) price = Number(off0.price) || null;
      // Jumia's Product.image is an ImageObject ({contentUrl: [...]}) — the
      // client expects a URL string, so unwrap it (verified 2026-12-06).
      if (!image && node.image) {
        const im = node.image;
        if (typeof im === 'string') image = im;
        else if (Array.isArray(im)) image = typeof im[0] === 'string' ? im[0] : (im[0] && (im[0].contentUrl || im[0].url)) || null;
        else if (im && typeof im === 'object') image = (Array.isArray(im.contentUrl) ? im.contentUrl[0] : im.contentUrl) || im.url || null;
      }
  }
  if (!name) name = cleanTitle(metaContent(html, 'og:title'));
  if (!image) image = metaContent(html, 'og:image');
  if (!price) price = priceFromText(metaContent(html, 'og:price:amount') || metaContent(html, 'product:price:amount'));
  if (!name) {
    const tm = html.match(/<title[^>]*>([^<]+)<\/title>/i);
    if (tm) name = cleanTitle(tm[1]);
  }
  let code = null;
  if (store === 'noon') {
    const cm = finalUrl.match(/\/([A-Z0-9]{10,})\/p\//) || pastedUrl.match(/\/([A-Z0-9]{10,})\/p\//);
    code = cm ? cm[1] : null;
    if (!price && code) price = priceNear(html, code);
  }
  if (store === 'amazon' && !price) {
    // Arabic Amazon pages show the price with جنيه, not EGP.
    const am = html.match(/<span class="a-offscreen">([^<]*(?:EGP|جنيه)[^<]*)<\/span>/);
    if (am) price = priceFromText(am[1]);
  }
  let tail = null;
  if (store === 'jumia') {
    const tm2 = finalUrl.match(/\/([^\/]+)\.html(?:[?#]|$)/) || pastedUrl.match(/\/([^\/]+)\.html(?:[?#]|$)/);
    if (tm2) {
      const mm = tm2[1].match(/(mpg\d+|\d{6,})$/);
      tail = mm ? mm[1] : null;
    }
  }
  return { name, price: price || null, image: image || null, code, tail };
}

async function resolveLink(rawUrl) {
  let u;
  try { u = new URL(rawUrl); } catch (e) { return { ok: false, error: 'bad_url' }; }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return { ok: false, error: 'bad_url' };
  let store = resolveStore(u.hostname);
  if (!store) return { ok: false, error: 'unsupported_store' };
  // Product-URL shape guard: a category/search/homepage link is not a
  // product, no matter the store — fail fast without fetching anything.
  let code = null, tail = null;
  if (store === 'noon') {
    const cm = u.href.match(/\/([A-Z0-9]{10,})\/p\//);
    if (!cm) return { ok: false, error: 'not_a_product' };
    code = cm[1];
  } else if (store === 'jumia') {
    const tm = u.pathname.match(/\/([^\/]+)\.html(?:[?#]|$)/);
    const mm = tm ? tm[1].match(/(mpg\d+|\d{6,})$/) : null;
    if (!tm || !mm) return { ok: false, error: 'not_a_product' };
    tail = mm[1];
  } else if (store === 'amazon') {
    const am = u.href.match(/\/(?:dp|gp\/product)\/([A-Z0-9]{10})(?:[\/?#]|$)/);
    if (!am) return { ok: false, error: 'not_a_product' };
  }
  const slugName = slugToName(u, store);
  // Noon product pages hang from datacenter IPs (verified: a plain fetch
  // never returns, while the Noon SEARCH page answers in <2s) — so for Noon
  // go straight to the slug + live-search path and pick by product code.
  if (store === 'noon' && slugName) {
    const n = await searchNoon(slugQuery(slugName), false);
    if (n.ok && n.results.length) {
      const best = pickNoonResult(n.results, code, slugName);
      if (best && noonCodeFromUrl(best.buyUrl) === code) {
        return { ok: true, store, name: best.name, price: best.price, currency: 'EGP', image: best.image, url: best.url, code, tail: null };
      }
      if (best) {
        return { ok: true, store, name: slugName, price: null, currency: 'EGP', image: null, url: u.href, code, tail: null, noonMatch: best };
      }
    }
    // Search found nothing usable: the slug still identifies the product.
    return { ok: true, store, name: slugName, price: null, currency: 'EGP', image: null, url: u.href, code, tail: null };
  }
  // Jumia / Amazon: try the product page first (fails fast on 403/503).
  // Jumia fetches use the bot UA + English language (see BOT_UA) so the
  // page stays on the English version (Arabic headers redirect to /ar/,
  // whose names don't match the catalog); Amazon keeps the browser UA.
  const res = await fetchHtml(u.href, 8000, store === 'jumia' ? BOT_UA : UA, store === 'jumia' ? 'en-US,en;q=0.9' : 'ar-EG,ar;q=0.9,en;q=0.8');
  if (res.ok) {
    const finalUrl = res.url || u.href;
    let finalHost = null;
    try { finalHost = new URL(finalUrl).hostname; } catch (e) { /* keep original */ }
    store = resolveStore(finalHost) || store;
    const parsed = parseProductPage(res.html, finalUrl, u.href, store);
    if (parsed.name && !isStubName(parsed.name)) {
      return { ok: true, store, name: parsed.name, price: parsed.price, currency: 'EGP', image: parsed.image, url: finalUrl, code: parsed.code || code, tail: parsed.tail || tail };
    }
  }
  // Page fetch failed (Jumia 403s datacenter IPs) or had no name: fall back
  // to the slug name + a live Noon search for a buyable alternative.
  if (slugName) {
    const n = await searchNoon(slugQuery(slugName), false);
    let noonMatch = null;
    if (n.ok && n.results.length) noonMatch = pickNoonResult(n.results, null, slugName);
    const out = { ok: true, store, name: slugName, price: null, currency: 'EGP', image: null, url: u.href, code, tail };
    if (noonMatch) out.noonMatch = noonMatch;
    return out;
  }
  return { ok: false, error: 'fetch_failed', status: res.status };
}
// --- RESOLVE-LINK END ---

export default {
  async fetch(request, env) {
    const u = new URL(request.url);
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });

    // POST /subscribe — save/replace a push subscription.
    // Body: {subscription: {endpoint, keys: {p256dh, auth}}, productIds: [...], interests: [...]}
    if (u.pathname === '/subscribe' && request.method === 'POST') {
      if (!env.PUSH_SUBS) return json({ error: 'PUSH_SUBS KV not bound' }, 500);
      let body;
      try { body = await request.json(); } catch (e) { return json({ error: 'bad json' }, 400); }
      const sub = body && body.subscription;
      if (!sub || !sub.endpoint || !sub.keys || !sub.keys.p256dh || !sub.keys.auth) {
        return json({ error: 'missing subscription' }, 400);
      }
      const productIds = Array.isArray(body.productIds) ? body.productIds.filter((x) => typeof x === 'string').slice(0, 200) : [];
      const interests = Array.isArray(body.interests) ? body.interests.filter((x) => typeof x === 'string').slice(0, 50) : [];
      const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(sub.endpoint));
      const id = [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, '0')).join('');
      const rec = {
        endpoint: sub.endpoint,
        keys: { p256dh: sub.keys.p256dh, auth: sub.keys.auth },
        productIds, interests, updatedAt: new Date().toISOString(),
      };
      await env.PUSH_SUBS.put('sub:' + id, JSON.stringify(rec));
      return json({ ok: true, stored: productIds.length + interests.length });
    }

    // GET /subs — debug listing: counts + hosts only, never endpoints/keys.
    if (u.pathname === '/subs' && request.method === 'GET') {
      if (!env.PUSH_SUBS) return json({ error: 'PUSH_SUBS KV not bound' }, 500);
      const listed = await env.PUSH_SUBS.list({ prefix: 'sub:', limit: 1000 });
      const subs = [];
      for (const k of listed.keys) {
        const v = await env.PUSH_SUBS.get(k.name, 'json');
        if (!v) continue;
        let host = '';
        try { host = new URL(v.endpoint).host; } catch (e) { /* ignore */ }
        subs.push({ host, productIds: v.productIds || [], interests: v.interests || [], updatedAt: v.updatedAt || null });
      }
      return json({ ok: true, count: subs.length, subs });
    }

    // POST /notify — {productId, title, body, url} + Authorization: Bearer <NOTIFY_TOKEN>.
    // Sends a Web Push to every stored subscription following that product.
    if (u.pathname === '/notify' && request.method === 'POST') {
      const auth = (request.headers.get('Authorization') || '').replace(/^Bearer\s+/i, '');
      let body = null;
      try { body = await request.json(); } catch (e) { /* fall through to 400 */ }
      const token = auth || (body && body.token) || '';
      if (!env.NOTIFY_TOKEN || token !== env.NOTIFY_TOKEN) return json({ error: 'unauthorized' }, 401);
      if (!body || !body.productId || !body.title) return json({ error: 'missing productId/title' }, 400);
      if (!env.VAPID_PRIVATE_KEY) return json({ error: 'VAPID_PRIVATE_KEY secret not set' }, 500);
      if (!env.PUSH_SUBS) return json({ error: 'PUSH_SUBS KV not bound' }, 500);
      const listed = await env.PUSH_SUBS.list({ prefix: 'sub:', limit: 1000 });
      const payload = {
        title: body.title,
        body: body.body || '',
        url: body.url || ('https://aboyehea.github.io/ishtryemta/products/' + body.productId + '.html'),
        productId: body.productId,
      };
      let sent = 0, failed = 0, gone = 0, matched = 0;
      const jobs = [];
      for (const k of listed.keys) {
        const v = await env.PUSH_SUBS.get(k.name, 'json');
        if (!v) continue;
        const follows = [...(v.productIds || []), ...(v.interests || [])];
        if (!follows.includes(body.productId)) continue;
        matched++;
        jobs.push((async () => {
          try {
            const status = await sendWebPush(v, payload, env);
            if (status === 201 || status === 200) { sent++; }
            else if (status === 404 || status === 410) { gone++; await env.PUSH_SUBS.delete(k.name); }
            else { failed++; }
          } catch (e) { failed++; }
        })());
      }
      await Promise.all(jobs);
      return json({ ok: true, matched, sent, failed, gone });
    }

    if (u.pathname === '/go') {
      const store = (u.searchParams.get('store') || '').toLowerCase();
      const target = u.searchParams.get('url') || '';
      if (!target) return json({ error: 'missing url' }, 400);
      let dest = target;
      // COMMISSION RULE: a Jumia redirect goes ONLY to a harvested jmia.io
      // deep link — never to the plain product URL (zero commission).
      if (store === 'jumia') {
        const deep = deepLinkFor(target);
        if (!deep) return json({ error: 'no_deep_link' }, 404);
        dest = deep;
      }
      return Response.redirect(dest, 302);
    }

    // GET /resolve-link?url=<product URL> — "ابحث بالرابط": identify a
    // pasted product link (store, name, price, image). ok:false + error
    // (bad_url | unsupported_store | fetch_failed | not_a_product) on failure.
    if (u.pathname === '/resolve-link') {
      const target = (u.searchParams.get('url') || '').trim();
      if (!target) return json({ error: 'missing url' }, 400);
      return json(await resolveLink(target));
    }

    if (u.pathname === '/search') {
      const q = (u.searchParams.get('q') || '').trim();
      if (!q) return json({ error: 'missing q' }, 400);
      const dbg = u.searchParams.get('debug') === '1';
      const [j, n, a] = await Promise.all([searchJumia(q, dbg), searchNoon(q, dbg), searchAmazon(q, dbg)]);
      // "SERVE NOON" RULE (owner strategy, 2026-12-06): Jumia results are
      // filtered against Noon's lowest price in THIS response — prices are
      // always real, the rule only decides show/hide:
      //  - tracked Jumia (buyUrl = harvested jmia.io) -> always shown, real
      //    comparison, cheapest wins, we earn either way;
      //  - untracked Jumia -> shown display-only (no buyUrl, no buy button)
      //    ONLY when its price is HIGHER than Noon's lowest (the pricier row
      //    makes Noon look cheapest, so the customer buys from Noon);
      //  - untracked Jumia priced <= Noon's lowest -> dropped entirely
      //    (showing it would send the customer to Jumia with no commission);
      //  - Noon empty (noonLow = Infinity) -> every untracked Jumia is
      //    dropped (no reference price to compare against).
      const noonLow = n.results.length ? Math.min(...n.results.map((r) => r.price)) : Infinity;
      const jFiltered = j.results.filter((r) => r.buyUrl || r.price > noonLow);
      const results = [...jFiltered, ...n.results, ...a.results].sort((a, b) => a.price - b.price);
      return json({
        query: q,
        at: new Date().toISOString(),
        results,
        sources: {
          jumia: { ok: j.ok, count: jFiltered.length, status: j.status, error: j.error, searchUrl: j.searchUrl, diag: j.diag },
          noon: { ok: n.ok, count: n.results.length, status: n.status, error: n.error, searchUrl: n.searchUrl, diag: n.diag },
          amazon: { ok: a.ok, count: a.results.length, status: a.status, error: a.error, searchUrl: a.searchUrl, diag: a.diag },
        },
      });
    }

    // --- DEMAND INTEL ROUTES BEGIN ---
    // POST /event — استقبال حدث مجهول من المتصفح (analytics.js).
    // تحقق صارم من الشكل ثم عدّاد في KV (ANALYTICS_KV المُجزّأ).
    // بلا مصادقة عمدًا (الحدث عام ومجهول) وبلا أي بيانات شخصية —
    // أي إساءة هنا تلوث الإحصائيات فقط ولا تمس المتجر أو الأفلييت
    // أو الأسعار. R2: حد معدل عام (بلا IP) + مفتاح إيقاف + عدّادات
    // مراقبة. فشل هذا المسار مستحيل أن يؤثر على /subscribe أو /subs
    // أو /notify: مسارات وKV منفصلة تمامًا (PUSH_SUBS لم تُلمس هنا).
    if (u.pathname === '/event' && request.method === 'POST') {
      // غياب binding التحليلات = تخطٍّ صامت بنجاح (لا يكسر المتجر).
      if (!env.ANALYTICS_KV) return json({ ok: true, recorded: false });
      if (await diKillSwitchOn(env)) return json({ error: 'analytics_paused' }, 503);
      if (!diCheckRate()) { diOpsBump('rateLimited'); return json({ error: 'rate_limited' }, 429); }
      let text;
      try { text = await request.text(); } catch (e) { diOpsBump('rejected'); return json({ error: 'bad body' }, 400); }
      if (text.length > DI_MAX_BODY_BYTES) { diOpsBump('tooLarge'); return json({ error: 'body too large' }, 413); }
      let body;
      try { body = JSON.parse(text); } catch (e) { diOpsBump('invalidJson'); return json({ error: 'bad json' }, 400); }
      const evt = diValidateEvent(body);
      if (!evt) { diOpsBump('rejected'); return json({ error: 'invalid event' }, 400); }
      if (evt.personal) diOpsBump('personalDropped');
      try { await diRecord(env, evt); } catch (e) { diOpsBump('kvErrors'); return json({ error: 'kv error' }, 500); }
      diOpsBump('recorded');
      // حفظ عدّادات المراقبة عند استحقاقها (مرة كل 10 دقائق لكل isolate).
      try { await diFlushOps(env); } catch (e) { /* لا تكسر الرد */ }
      return json({ ok: true });
    }

    // GET /stats?days=N — إحصائيات مجمّعة للوحة stats.html وtop20.py.
    // R2: يتطلب Authorization: Bearer <STATS_TOKEN> (سر Worker يضبطه
    // المالك). عدّادات فقط؛ نصوص البحث النادرة (أقل من 3 مرات) تُحذف.
    // الأيام بتوقيت القاهرة. بلا cache. يشمل قسم ops للمراقبة.
    // R3: قراءة جماعية — نافذة 30 يومًا ≈ 90 عملية KV (انظر diStats).
    if (u.pathname === '/stats' && request.method === 'GET') {
      if (!env.ANALYTICS_KV) return json({ error: 'analytics_not_configured' }, 503);
      const auth = diStatsAuthorized(request, env);
      if (auth === 'not_configured') return json({ error: 'stats_not_configured' }, 503);
      if (auth !== 'ok') return json({ error: 'unauthorized' }, 401);
      let days = parseInt(u.searchParams.get('days') || '7', 10);
      if (!days || days < 1) days = 7;
      if (days > DI_MAX_DAYS) days = DI_MAX_DAYS;
      let data;
      try {
        data = await diStats(env, days);
      } catch (e) {
        // السقف الدفاعي (R3): نافذة تكلف أكثر من 950 عملية KV — ترفض
        // نظيفًا بـ 503 بدل الفشل في منتصف القراءة. بالقيم الحالية
        // لا يحدث أبدًا (30 يومًا ≈ 90 عملية).
        if (e && e.message === 'stats_too_large') {
          return json({ error: 'stats_too_large', message: 'window too large for the KV operation budget; use fewer days' }, 503);
        }
        throw e;
      }
      data.ops = await diReadOps(env, days);
      return new Response(JSON.stringify(data), {
        status: 200,
        headers: { 'Content-Type': 'application/json; charset=utf-8', ...CORS, 'Cache-Control': 'no-store' },
      });
    }
    // --- DEMAND INTEL ROUTES END ---

    return json({ service: 'ishtryemta-live', ok: true, endpoints: ['/search?q=...', '/resolve-link?url=...', '/go?store=jumia&url=...', 'POST /subscribe', 'POST /notify', 'GET /subs', 'POST /event', 'GET /stats?days=7'] });
  },
};
