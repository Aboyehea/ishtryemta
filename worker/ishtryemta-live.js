// ishtryemta live-search worker — Cloudflare Workers (free tier, 100k req/day)
// GET /search?q=...  -> live results: NOON (buyUrl = product URL + our UTM) +
// JUMIA TRACKED ONLY (owner order 2026-12-13 18:48, amending 18:35 noon-only:
// a Jumia result appears ONLY when its jmia.io deep link is already harvested;
// untracked Jumia is dropped before responding — no display-only in live
// search. Amazon stays out of live search and out of this worker entirely:
// Amazon.eg forbids scraping its pages, so Amazon is link-only on the site.)
// GET /go?store=jumia&url=<product-url> -> 302 to the harvested JForce deep link; 404 when none was harvested (never a plain Jumia URL — zero commission).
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
const BOT_UA = 'IshtryemtaBot/1.0 (+https://ishtryemta.com/)';
const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type, Authorization' };

// ===== SEARCH ALIASES — generated from search-aliases.json by sync_search_aliases.py. Do not edit by hand. =====
const SEARCH_GROUPS = [{"id":"case","forms":["كفر","كفرات","غطاء","غطاءات","جراب","جرابات","حافظه","حافظة","case","cover"],"primary":{"ar":"كفر","en":"case"}},{"id":"charger","forms":["شاحن","شواحن","charger","chargers"],"primary":{"ar":"شاحن","en":"charger"}},{"id":"cable","forms":["كابل","كيبل","كابلات","cable","cables"],"primary":{"ar":"كابل","en":"cable"}},{"id":"protector","forms":["سكرين","فيلم حمايه","فيلم حماية","شاشه حمايه","screen protector","protector"],"primary":{"ar":"سكرين حماية","en":"screen protector"}},{"id":"iphone","forms":["iphone","ايفون","ابل","apple"],"primary":{"ar":"ايفون","en":"iphone"}},{"id":"samsung","forms":["samsung","سامسونج","جالاكسي","galaxy"],"primary":{"ar":"سامسونج","en":"samsung"}},{"id":"xiaomi","forms":["xiaomi","شاومي","شياومي"],"primary":{"ar":"شاومي","en":"xiaomi"}},{"id":"redmi","forms":["redmi","ريدمي","ريدمى"],"primary":{"ar":"ريدمي","en":"redmi"}},{"id":"realme","forms":["realme","ريلمي","ريلمى"],"primary":{"ar":"ريلمي","en":"realme"}},{"id":"infinix","forms":["infinix","انفينكس","انفنكس"],"primary":{"ar":"انفينكس","en":"infinix"}},{"id":"honor","forms":["honor","هونر"],"primary":{"ar":"هونر","en":"honor"}},{"id":"oppo","forms":["oppo","اوبو"],"primary":{"ar":"اوبو","en":"oppo"}},{"id":"huawei","forms":["huawei","هواوي"],"primary":{"ar":"هواوي","en":"huawei"}},{"id":"tecno","forms":["tecno","تكنو"],"primary":{"ar":"تكنو","en":"tecno"}},{"id":"nokia","forms":["nokia","نوكيا"],"primary":{"ar":"نوكيا","en":"nokia"}},{"id":"lenovo","forms":["lenovo","لينوفو"],"primary":{"ar":"لينوفو","en":"lenovo"}},{"id":"dell","forms":["dell","ديل"],"primary":{"ar":"ديل","en":"dell"}},{"id":"hp","forms":["hp","اتش بي","hp laptop"],"primary":{"ar":"اتش بي","en":"hp"}},{"id":"asus","forms":["asus","اسوس"],"primary":{"ar":"اسوس","en":"asus"}},{"id":"acer","forms":["acer","ايسر"],"primary":{"ar":"ايسر","en":"acer"}},{"id":"toshiba","forms":["toshiba","توشيبا"],"primary":{"ar":"توشيبا","en":"toshiba"}},{"id":"lg","forms":["lg","ال جي","إل جي"],"primary":{"ar":"ال جي","en":"lg"}},{"id":"sony","forms":["sony","سوني"],"primary":{"ar":"سوني","en":"sony"}},{"id":"playstation","forms":["playstation","بلايستيشن","بلاي ستيشن","ps5","ps4"],"primary":{"ar":"بلايستيشن","en":"playstation"}},{"id":"xbox","forms":["xbox","اكس بوكس","إكس بوكس"],"primary":{"ar":"اكس بوكس","en":"xbox"}},{"id":"nintendo","forms":["nintendo","نينتندو","سويتش","switch"],"primary":{"ar":"نينتندو","en":"nintendo"}},{"id":"anker","forms":["anker","انكر","ساوندكور","soundcore"],"primary":{"ar":"انكر","en":"anker"}},{"id":"ugreen","forms":["ugreen","يوجرين"],"primary":{"ar":"يوجرين","en":"ugreen"}},{"id":"jbl","forms":["jbl"],"primary":{"ar":"jbl","en":"jbl"}},{"id":"casio","forms":["casio","كاسيو"],"primary":{"ar":"كاسيو","en":"casio"}},{"id":"philips","forms":["philips","فيليبس"],"primary":{"ar":"فيليبس","en":"philips"}},{"id":"braun","forms":["braun","براون"],"primary":{"ar":"براون","en":"braun"}},{"id":"haier","forms":["haier","هاير"],"primary":{"ar":"هاير","en":"haier"}},{"id":"fresh","forms":["fresh","فريش"],"primary":{"ar":"فريش","en":"fresh"}},{"id":"unionaire","forms":["unionaire","يونيون اير"],"primary":{"ar":"يونيون اير","en":"unionaire"}},{"id":"zanussi","forms":["zanussi","زانوسي"],"primary":{"ar":"زانوسي","en":"zanussi"}},{"id":"ariston","forms":["ariston","اريستون"],"primary":{"ar":"اريستون","en":"ariston"}},{"id":"tornado","forms":["tornado","تورنيدو"],"primary":{"ar":"تورنيدو","en":"tornado"}},{"id":"midea","forms":["midea","ميديا"],"primary":{"ar":"ميديا","en":"midea"}},{"id":"sharp","forms":["sharp","شارب"],"primary":{"ar":"شارب","en":"sharp"}},{"id":"total","forms":["total","توتال"],"primary":{"ar":"توتال","en":"total"}},{"id":"bosch","forms":["bosch","بوش"],"primary":{"ar":"بوش","en":"bosch"}},{"id":"logitech","forms":["logitech","لوجيتك"],"primary":{"ar":"لوجيتك","en":"logitech"}},{"id":"microsoft","forms":["microsoft","مايكروسوفت"],"primary":{"ar":"مايكروسوفت","en":"microsoft"}},{"id":"adidas","forms":["adidas","اديداس"],"primary":{"ar":"اديداس","en":"adidas"}},{"id":"phones","cat":"phones","forms":["موبايل","موبايلات","تليفون","تليفونات","هاتف","هواتف","جوال","phone","phones","smartphone","mobile"],"primary":{"ar":"موبايل","en":"smartphone"},"catOnly":true},{"id":"laptops","cat":"laptops","forms":["لابتوب","لابتوبات","لاب توب","لاب توبات","كمبيوتر","كمبيوترات","laptop","laptops","notebook","pc"],"primary":{"ar":"لابتوب","en":"laptop"},"catOnly":true},{"id":"tv","cat":"screens","name":["بوصه","بوصة"," tv","تي في","تلفزيون","تلفزيونات","شاشه","شاشة"],"forms":["تلفزيون","تلفزيونات","تليفزيون","تي في","tv","television","شاشه","شاشة"],"primary":{"ar":"تلفزيون","en":"tv"}},{"id":"fridge","cat":"big","forms":["ثلاجه","ثلاجة","تلاجه","تلاجة","ثلاجات","refrigerator","fridge"],"primary":{"ar":"ثلاجة","en":"refrigerator"}},{"id":"freezer","cat":"big","forms":["ديب فريزر","فريزر","freezer"],"primary":{"ar":"ديب فريزر","en":"freezer"}},{"id":"washing","cat":"big","forms":["غساله","غسالة","غسالات","washing machine","washer"],"primary":{"ar":"غسالة","en":"washing machine"}},{"id":"dishwasher","cat":"big","forms":["غساله اطباق","غسالة اطباق","غسالة أطباق","dishwasher"],"primary":{"ar":"غسالة أطباق","en":"dishwasher"}},{"id":"cooker","cat":"big","forms":["بوتاجاز","بوتجاز","بوتوجاز","فرن","cooker","oven","stove"],"primary":{"ar":"بوتاجاز","en":"cooker"}},{"id":"ac","cat":"big","forms":["تكييف","تكييفات","مكيف","air conditioner","conditioner"],"primary":{"ar":"تكييف","en":"air conditioner"}},{"id":"heater","cat":"heaters","forms":["سخان","سخانات","سخان كهرباء","سخانات كهرباء","سخان غاز","سخانات غاز","water heater","heater"],"primary":{"ar":"سخان","en":"water heater"}},{"id":"room-heater","cat":"heaters","forms":["دفاية","دفايات","دفايه","دفايات","دفاية كهرباء","دفايات كهرباء","دفاية زيت","دفاية غاز","room heater"],"primary":{"ar":"دفاية","en":"room heater"}},{"id":"vacuum","forms":["مكنسه","مكنسة","مكانس","vacuum","vacuum cleaner"],"primary":{"ar":"مكنسة","en":"vacuum cleaner"}},{"id":"microwave","cat":"kitchen","forms":["ميكروويف","ميكرويف","microwave"],"primary":{"ar":"ميكروويف","en":"microwave"}},{"id":"airfryer","cat":"kitchen","forms":["قلايه","قلاية","قلايات","air fryer","airfryer","fryer"],"primary":{"ar":"قلاية هوائية","en":"air fryer"}},{"id":"blender","cat":"kitchen","forms":["خلاط","خلاطات","blender"],"primary":{"ar":"خلاط","en":"blender"}},{"id":"kettle","cat":"kitchen","forms":["كاتيل","غلايه","غلاية","kettle"],"primary":{"ar":"غلاية","en":"kettle"}},{"id":"iron","forms":["مكواه","مكواة","مكوات","steam iron"],"primary":{"ar":"مكواة","en":"steam iron"}},{"id":"fan","cat":"home","forms":["مروحه","مروحة","مراوح","fan"],"primary":{"ar":"مروحة","en":"fan"}},{"id":"audio","cat":"audio","forms":["سماعات","سماعه","سماعة","هيدفون","headphones","earbuds","headset"],"primary":{"ar":"سماعات","en":"headphones"}},{"id":"speaker","forms":["سبيكر","مكبر صوت","speaker","soundbar","ساوند بار"],"primary":{"ar":"سبيكر","en":"speaker"}},{"id":"watch","cat":"watches","forms":["ساعه","ساعة","ساعات","watch","watches","smartwatch"],"primary":{"ar":"ساعة","en":"watch"},"catOnly":true},{"id":"powerbank","cat":"power-banks","forms":["باور بانك","باوربانك","power bank","powerbank"],"primary":{"ar":"باور بانك","en":"power bank"},"catOnly":true},{"id":"perfume","cat":"perfumes","forms":["عطر","عطور","perfume"],"primary":{"ar":"عطر","en":"perfume"},"catOnly":true},{"id":"shoes","cat":"shoes","forms":["حذاء","جزمه","جزمة","shoes","sneakers"],"primary":{"ar":"حذاء","en":"shoes"},"catOnly":true},{"id":"gaming","cat":"gaming","forms":["جيمنج","gaming","لعبة","العاب"],"primary":{"ar":"جيمنج","en":"gaming"},"catOnly":true}];
// ===== END SEARCH ALIASES =====

// Arabic normalisation, identical to the site's normAr: hamza forms unified,
// ة→ه, ى→ي, Arabic-Indic digits to ASCII, diacritics/tatweel/zero-width marks
// stripped, spaces collapsed. A shopper types «ايفون» or «آيفون»; the stores
// index one spelling and answer nothing for the other, so we normalise first
// and try the variants below.
function normArW(s) {
  return String(s || '').toLowerCase()
    .replace(/[أإآٱ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي')
    .replace(/[٠-٩]/g, (d) => '٠١٢٣٤٥٦٧٨٩'.indexOf(d))
    .replace(/[\u064B-\u0655\u0640\u200B-\u200F]/g, '')
    .replace(/\s+/g, ' ').trim();
}

/* Noon warm-cache keys: writers historically stored the raw query («قهوة»)
   while search reads the normalised form («قهوه»), so fresh seeds were
   shadowed by a stale normalised entry. Read both spellings and take the
   newest; all writers below now store the normalised key. */
async function noonWarmGet(env, cand) {
  const keys = [];
  for (const k of [normArW(cand), String(cand || '').toLowerCase().replace(/\s+/g, ' ').trim()]) {
    if (k && keys.indexOf(k) < 0) keys.push(k);
  }
  let best = null;
  for (const k of keys) {
    try {
      const e = await env.PUSH_SUBS.get('noonwarm:' + k.slice(0, 100), 'json');
      if (e && e.at && (!best || Date.parse(e.at) > Date.parse(best.at))) best = e;
    } catch { /* a missing spelling is fine */ }
  }
  return best;
}

const ALIAS_TOKENS = {};
const ALIAS_PHRASES = [];
const ALIAS_GROUPS = {};
SEARCH_GROUPS.forEach((g) => {
  ALIAS_GROUPS[g.id] = g;
  (g.forms || []).forEach((f) => {
    const n = normArW(f);
    if (!n) return;
    [n, n.replace(/\s+/g, '')].forEach((t) => {
      if (!ALIAS_TOKENS[t]) ALIAS_TOKENS[t] = [];
      if (ALIAS_TOKENS[t].indexOf(g.id) < 0) ALIAS_TOKENS[t].push(g.id);
    });
    if (n.indexOf(' ') > 0) ALIAS_PHRASES.push([n, n.replace(/\s+/g, '')]);
  });
});

// Query variants for the live stores, in the order we try them: the raw query,
// the same query with split words joined («لاب توب» → «لابتوب»), then the
// English alias of every brand/category word, then the Arabic alias. Noon and
// Jumia answer «iphone 15» and return nothing for «ايفون 15», so without the
// English variant an Arabic shopper never reaches the same product.
function queryVariants(q) {
  const raw = String(q || '').replace(/\s+/g, ' ').trim();
  const base = normArW(raw);
  let joined = base;
  ALIAS_PHRASES.forEach((ph) => { joined = joined.split(ph[0]).join(ph[1]); });
  const toks = joined.split(' ').filter(Boolean);
  const en = [], ar = [];
  toks.forEach((t) => {
    const ids = ALIAS_TOKENS[t];
    const g = ids && ids.length ? (ALIAS_GROUPS[ids[0]] || {}) : null;
    const pr = (g && g.primary) || {};
    en.push(pr.en || t);
    ar.push(pr.ar ? normArW(pr.ar) : t);
  });
  const out = [];
  const baseNorm = normArW(raw);
  const push = (v) => {
    const s2 = String(v || '').replace(/\s+/g, ' ').trim();
    if (!s2 || out.indexOf(s2) >= 0) return;
    /* A variant that normalises to the same string as the raw query asks the
       store the same question twice; skip it. */
    if (s2 !== raw && normArW(s2) === baseNorm) return;
    out.push(s2);
  };
  push(raw);
  push(en.join(' '));
  push(ar.join(' '));
  /* The joined form only matters when an Arabic word was written split
     («لاب توب»); for any other query it is just the normalised duplicate. */
  if (joined !== base && /[\u0600-\u06FF]/.test(base)) push(joined);
  return out.slice(0, 3);
}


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
const VAPID_SUBJECT = 'https://ishtryemta.com/';
// Payload format the encryptor below implements. 1 = the draft-era scheme that
// FCM accepted and Chrome silently discarded (2026-12-19 incident); 2 = RFC
// 8291/8188. Bump only with the encryptor, and keep tests/push_format_test.mjs
// passing — it decrypts a real payload the way a browser does.
const PUSH_FMT = 2;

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

// Encrypt one payload for one subscription (RFC 8291 aes128gcm, RFC 8188 body).
// Returns {body, salt, serverPub}; the salt and the server key travel inside
// the body header, which is what a browser reads — the draft-era headers
// (Encryption/Crypto-Key) are not understood by current Chrome/Firefox and a
// payload built for them is accepted by FCM and then silently dropped.
async function encryptPush(sub, payloadObj) {
  const clientPub = b64urlDecode(sub.keys.p256dh);
  const auth = b64urlDecode(sub.keys.auth);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const serverKeys = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
  const serverPub = new Uint8Array(await crypto.subtle.exportKey('raw', serverKeys.publicKey));
  const clientKey = await crypto.subtle.importKey('raw', clientPub, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
  const ecdh = new Uint8Array(await crypto.subtle.deriveBits({ name: 'ECDH', public: clientKey }, serverKeys.privateKey, 256));
  // RFC 8291 §3.4: IKM = HKDF(auth_secret, ecdh_secret, "WebPush: info" || 0 || ua_public || as_public, 32)
  const ikmKey = await hmacSha256(auth, ecdh);
  const keyInfo = concatBytes(new TextEncoder().encode('WebPush: info'), new Uint8Array([0]), clientPub, serverPub);
  const ikm = (await hmacSha256(ikmKey, concatBytes(keyInfo, new Uint8Array([1])))).slice(0, 32);
  // RFC 8188 §2.2: PRK = HKDF-Extract(message salt, IKM); CEK and NONCE expand from it.
  const prk = await hmacSha256(salt, ikm);
  const cek = (await hmacSha256(prk, concatBytes(new TextEncoder().encode('Content-Encoding: aes128gcm'), new Uint8Array([0, 1])))).slice(0, 16);
  const nonce = (await hmacSha256(prk, concatBytes(new TextEncoder().encode('Content-Encoding: nonce'), new Uint8Array([0, 1])))).slice(0, 12);
  const record = concatBytes(new TextEncoder().encode(JSON.stringify(payloadObj)), new Uint8Array([2]));
  const aesKey = await crypto.subtle.importKey('raw', cek, { name: 'AES-GCM' }, false, ['encrypt']);
  const ciphertext = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce }, aesKey, record));
  // Body header: salt(16) || record size(4) || key id length(1) || key id(65).
  const header = concatBytes(salt, new Uint8Array([0x00, 0x00, 0x10, 0x00]), new Uint8Array([serverPub.length]), serverPub);
  return { body: concatBytes(header, ciphertext), salt: b64urlEncode(salt), serverPub: b64urlEncode(serverPub) };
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
      'Authorization': 'vapid t=' + jwt + ', k=' + VAPID_PUBLIC_KEY,
      'Urgency': 'high',
      'TTL': '86400',
    },
    body: enc.body,
  });
  return res.status;
}
// --- WEB PUSH END ---

// Jumia product-URL tail -> harvested JForce deep link (jmia.io).
// Static snapshot regenerated 2026-12-13 from products.json (165 links, was 44);
// at runtime getJumiaDeep() merges in the published products.json (1h module
// cache) so daily JForce links join automatically. Tails are the unique id
// at the end of the Jumia product URL (mpg... or the numeric id) — the same
// tail Jumia search-result URLs carry (verified against live results).
const JUMIA_DEEP = {
  '116159564': 'https://jmia.io/AaTa1ls',
  '125189305': 'https://jmia.io/IXEg6Mc',
  '130035297': 'https://jmia.io/JgT9p24',
  '130235562': 'https://jmia.io/KD456Lw',
  '130598786': 'https://jmia.io/f9L9Ohh',
  '130603668': 'https://jmia.io/EXqcQBF',
  '131931982': 'https://jmia.io/Z79CMrF',
  '133041935': 'https://jmia.io/aQzoMZv',
  '133551027': 'https://jmia.io/Cxopd8P',
  '133563621': 'https://jmia.io/qs3wGaO',
  '133565087': 'https://jmia.io/MwDVr1v',
  '133608272': 'https://jmia.io/chrhlbX',
  '133621740': 'https://jmia.io/SyRXnAP',
  '133711734': 'https://jmia.io/k1nQPjg',
  '133743842': 'https://jmia.io/70nrGeQ',
  '133782404': 'https://jmia.io/AGWk14A',
  '133884584': 'https://jmia.io/n6rbnGq',
  '133902232': 'https://jmia.io/hLkHKiN',
  '133915272': 'https://jmia.io/GGbYAes',
  '133948567': 'https://jmia.io/bT7RkUv',
  '133949061': 'https://jmia.io/R0n7bBW',
  '133949071': 'https://jmia.io/RAvMwoJ',
  '133953278': 'https://jmia.io/jIFp6MT',
  '133977043': 'https://jmia.io/FhqrY8j',
  '133987537': 'https://jmia.io/Ec5VKWK',
  '134004202': 'https://jmia.io/O0aUhEm',
  '134006960': 'https://jmia.io/zIuQX6q',
  '134007694': 'https://jmia.io/FCQ6AFi',
  '134038835': 'https://jmia.io/j9zLJjJ',
  '134045236': 'https://jmia.io/bo0n7Wa',
  '134057213': 'https://jmia.io/RN58Hnx',
  '134070533': 'https://jmia.io/ZXpgqrE',
  '134077036': 'https://jmia.io/W9GJCWx',
  '134124765': 'https://jmia.io/YSTNf7k',
  '134145644': 'https://jmia.io/lhNDk33',
  '134163219': 'https://jmia.io/skPqv7T',
  '134180273': 'https://jmia.io/FCLWwZx',
  '134182296': 'https://jmia.io/9bUXQv7',
  '134185963': 'https://jmia.io/PhkpGVb',
  '134199523': 'https://jmia.io/XlyZHB9',
  '134215663': 'https://jmia.io/tpl5L3J',
  '134221494': 'https://jmia.io/xV1594E',
  '134233475': 'https://jmia.io/Z3B8PUR',
  '134237295': 'https://jmia.io/gByoW4X',
  '134258444': 'https://jmia.io/Q4w1tG5',
  '134268906': 'https://jmia.io/Fo9mfyI',
  '134270679': 'https://jmia.io/TRyMMe1',
  '134272592': 'https://jmia.io/lVurOjg',
  '134292045': 'https://jmia.io/zsx6Qky',
  '134327220': 'https://jmia.io/agN6H8a',
  '134338418': 'https://jmia.io/SNVjH7k',
  '134338424': 'https://jmia.io/qKA2XAJ',
  '134346021': 'https://jmia.io/HoIwDmr',
  '134376719': 'https://jmia.io/vl3KYAK',
  '134427968': 'https://jmia.io/XcuWE9l',
  '134437792': 'https://jmia.io/K0fGrJI',
  '134445466': 'https://jmia.io/t6djreL',
  '134450541': 'https://jmia.io/leCUM6j',
  '134469342': 'https://jmia.io/7pJ7B6D',
  '134470436': 'https://jmia.io/lF1HiD1',
  '134481323': 'https://jmia.io/lOv2XyW',
  '134485555': 'https://jmia.io/nx6pyNz',
  '134491098': 'https://jmia.io/HQUt4ju',
  '134515918': 'https://jmia.io/mrI1D7D',
  '134515924': 'https://jmia.io/rqXbuYA',
  '134526497': 'https://jmia.io/Fz3EiB9',
  '134530951': 'https://jmia.io/5GjKqCf',
  '134548637': 'https://jmia.io/teFiMWG',
  '134611637': 'https://jmia.io/LIICmO8',
  '134627694': 'https://jmia.io/M5POEWj',
  '134631792': 'https://jmia.io/PvnZm7w',
  '134635380': 'https://jmia.io/cc4FqiQ',
  '134643328': 'https://jmia.io/RF8f5NW',
  '134657240': 'https://jmia.io/SEzy9b9',
  '134680415': 'https://jmia.io/8SUbIUW',
  '134680418': 'https://jmia.io/Ktv7Z5E',
  '134680487': 'https://jmia.io/8iu7eEO',
  '134699146': 'https://jmia.io/SQwhgdv',
  '134706571': 'https://jmia.io/ODFsRTh',
  '134739651': 'https://jmia.io/qUfgeyP',
  '134784237': 'https://jmia.io/lcTcmsF',
  '134799971': 'https://jmia.io/hqtvBEA',
  '134894667': 'https://jmia.io/YjXbG7f',
  '134919118': 'https://jmia.io/eycJQOA',
  '134922979': 'https://jmia.io/v9lq9fH',
  '134961497': 'https://jmia.io/4b2hUUl',
  '134977355': 'https://jmia.io/aE3huJa',
  '134981223': 'https://jmia.io/I9xYGwg',
  '134984131': 'https://jmia.io/FZoUJpK',
  '134984150': 'https://jmia.io/CcAWXjI',
  '134989838': 'https://jmia.io/ptx2kOG',
  '135009109': 'https://jmia.io/HZJRv7c',
  '135051570': 'https://jmia.io/HKbNZA6',
  '135073628': 'https://jmia.io/mUU4AkD',
  '135073877': 'https://jmia.io/hNZXCwE',
  '135107257': 'https://jmia.io/SMDwNw9',
  '135108725': 'https://jmia.io/zK3TIsu',
  '135115067': 'https://jmia.io/sHjQy4H',
  '135118305': 'https://jmia.io/bXBR3aB',
  '135124860': 'https://jmia.io/SpZ6jYQ',
  '135136946': 'https://jmia.io/WhzNLSV',
  '135137213': 'https://jmia.io/3oE4PDh',
  '135148900': 'https://jmia.io/U882uO2',
  '135148901': 'https://jmia.io/OtfjeRj',
  '135175152': 'https://jmia.io/yAm0M1t',
  '135184302': 'https://jmia.io/lV7i5jW',
  '135196059': 'https://jmia.io/Ey646Xw',
  '135196509': 'https://jmia.io/GX1fHog',
  '135203914': 'https://jmia.io/Gxpz5nm',
  '135204650': 'https://jmia.io/fQLkp4n',
  '135231614': 'https://jmia.io/mHJ0J6l',
  '135233345': 'https://jmia.io/XwEEYvk',
  '135233787': 'https://jmia.io/saaBhOz',
  '135241110': 'https://jmia.io/7xRSx87',
  '135241132': 'https://jmia.io/zW5sKSG',
  '135243348': 'https://jmia.io/gk5Uwe5',
  '135248432': 'https://jmia.io/BQ5Qb0Z',
  '135248599': 'https://jmia.io/pk9LT0y',
  '135255033': 'https://jmia.io/LF2lfCp',
  '135259071': 'https://jmia.io/FIounSD',
  '135261448': 'https://jmia.io/aJHqePQ',
  '135270981': 'https://jmia.io/Zku3sAi',
  '135274080': 'https://jmia.io/4fwTRJI',
  '135291561': 'https://jmia.io/7nx6iyx',
  '135291736': 'https://jmia.io/V8WE10i',
  '135301093': 'https://jmia.io/EcLzm9O',
  '135337044': 'https://jmia.io/MKZ0ENw',
  '135337045': 'https://jmia.io/iV4VwDz',
  '135346442': 'https://jmia.io/2ruwJJZ',
  '135351388': 'https://jmia.io/yNfmZcs',
  '135356023': 'https://jmia.io/hAZnYLF',
  '135403905': 'https://jmia.io/MgIzJdv',
  '135443390': 'https://jmia.io/ggnaPN3',
  '135460658': 'https://jmia.io/LfEKWki',
  '135461656': 'https://jmia.io/fWagfJe',
  '135491300': 'https://jmia.io/b7uF3ql',
  '135493618': 'https://jmia.io/BHqDSwn',
  '23081069': 'https://jmia.io/WMNz6oE',
  '25270728': 'https://jmia.io/KzmyG3D',
  '30915897': 'https://jmia.io/Qa3R5cD',
  '32835507': 'https://jmia.io/2LQIwZC',
  '39067424': 'https://jmia.io/2EjZ0dn',
  '44388557': 'https://jmia.io/viwgdDy',
  '45702866': 'https://jmia.io/beny0Tk',
  '46125726': 'https://jmia.io/6FRhx5T',
  '95314097': 'https://jmia.io/zY8q44V',
  'mpg1114698': 'https://jmia.io/liDcRua',
  'mpg1154126': 'https://jmia.io/9G5vvA0',
  'mpg3898417': 'https://jmia.io/JAGKg1T',
  'mpg3898893': 'https://jmia.io/J7uHh4w',
  'mpg3921203': 'https://jmia.io/ESAJrbV',
  'mpg3927715': 'https://jmia.io/7zD5CYH',
  'mpg3930613': 'https://jmia.io/enx5IJu',
  'mpg3959075': 'https://jmia.io/PqCns6s',
  'mpg3964923': 'https://jmia.io/SvOQ107',
  'mpg3966375': 'https://jmia.io/CSkiQzh',
  'mpg3967965': 'https://jmia.io/sLIPeV4',
  'mpg3968142': 'https://jmia.io/1hUzHuf',
  'mpg3968961': 'https://jmia.io/8qjyMLC',
  'mpg3969706': 'https://jmia.io/4BE4I1A',
  'mpg3970089': 'https://jmia.io/x6m1A6Q',
  'mpg3974937': 'https://jmia.io/nemcTqM',
  'mpg765612': 'https://jmia.io/rE6EyJ2',
  'mpg847261': 'https://jmia.io/qSyg7yO',
  'mpg981402': 'https://jmia.io/191Komy',
};

let jumiaDeepCache = null; // {at, map}
async function getJumiaDeep() {
  if (jumiaDeepCache && Date.now() - jumiaDeepCache.at < 3600000) return jumiaDeepCache.map;
  const map = { ...JUMIA_DEEP };
  try {
    const res = await fetch('https://ishtryemta.com/products.json', { headers: { 'User-Agent': BOT_UA } });
    if (res.ok) {
      const data = await res.json();
      for (const p of (data.products || [])) {
        for (const r of (p.retailers || [])) {
          if (r.store !== 'jumia' || !r.affiliate_url || !r.affiliate_url.includes('jmia.io') || !r.url) continue;
          const m = r.url.match(/-(mpg\d+|\d{6,})\.html/);
          if (m) map[m[1]] = r.affiliate_url;
        }
      }
    }
  } catch { /* static map still applies */ }
  jumiaDeepCache = { at: Date.now(), map };
  return map;
}

function deepLinkFor(url, map) {
  const m = String(url).match(/-(mpg\d+|\d{6,})\.html/);
  const deep = map || JUMIA_DEEP;
  if (m && deep[m[1]]) return deep[m[1]];
  for (const [tail, link] of Object.entries(deep)) {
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

// Retryable upstream failures (transient — a second attempt often succeeds):
// network/timeout (status 0), rate limit (429), server/origin errors (5xx
// incl. Cloudflare 520-524). 4xx (403 bot wall, 404) are NOT retried —
// retrying a wall only burns time and looks like abuse. One retry (2
// attempts total) with a 500ms pause: the 2026-12-07 outages (Jumia
// timeout, Noon 520, Amazon 503, twice, all three stores at once) would
// have been absorbed instead of returning zero results.
const RETRYABLE = (s) => s === 0 || s === 429 || (s >= 500 && s <= 599);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function fetchHtml(url, ms = 8000, ua = UA, lang = 'ar-EG,ar;q=0.9,en;q=0.8', tries = 2, extraHeaders = null) {
  let last = { ok: false, status: 0, error: 'unknown', attempts: 0 };
  for (let attempt = 1; attempt <= tries; attempt++) {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), ms);
    try {
      const r = await fetch(url, {
        signal: ctrl.signal,
        headers: { 'User-Agent': ua, 'Accept': 'text/html,application/xhtml+xml', 'Accept-Language': lang, ...(extraHeaders || {}) },
        redirect: 'follow',
      });
      if (r.ok) {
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
          if (!r2.ok) throw { status: r2.status };
          html = await r2.text();
          finalUrl = r2.url || target;
        }
        return { ok: true, html, url: finalUrl, attempts: attempt };
      }
      last = { ok: false, status: r.status, error: 'http_' + r.status, attempts: attempt };
      if (!RETRYABLE(r.status)) return last;
    } catch (e) {
      if (e && typeof e.status === 'number') {
        last = { ok: false, status: e.status, error: 'http_' + e.status, attempts: attempt };
        if (!RETRYABLE(e.status)) return last;
      } else {
        // Network error / timeout (AbortError) — retryable.
        last = { ok: false, status: 0, error: String(e && e.name || e), attempts: attempt };
      }
    } finally {
      clearTimeout(t);
    }
    if (attempt < tries) await sleep(500);
  }
  return last;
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

async function searchJumia(q, debug, deepMap) {
  // Non-/ar/ catalog: English product names (match the catalog) and "EGP"
  // prices. Fetched with the bot UA + English language (see BOT_UA) — a
  // browser UA gets the Cloudflare challenge here, and Arabic headers make
  // Jumia redirect product pages to /ar/ (Arabic names, harder to match).
  const url = 'https://www.jumia.com.eg/catalog/?q=' + encodeURIComponent(q);
  const res = await fetchHtml(url, 8000, BOT_UA, 'en-US,en;q=0.9');
  if (!res.ok) return { store: 'jumia', ok: false, status: res.status, error: res.error || null, attempts: res.attempts, searchUrl: url, results: [] };
  const items = jumiaSearchResults(res.html);
  // TRACKED ONLY (owner order 2026-12-13 18:48): keep a Jumia result ONLY
  // when its harvested jmia.io deep link exists; buyUrl IS that link.
  // Untracked results are dropped here, before responding — never
  // display-only, never plain Jumia URL, so a customer can never buy
  // untracked. Filter runs over ALL parsed cards, then cap at 12.
  const tracked = items.map((r) => {
    r.buyUrl = deepLinkFor(r.url, deepMap);
    return r;
  }).filter((r) => r.buyUrl && r.buyUrl.includes('jmia.io'));
  const out = { store: 'jumia', ok: true, status: 200, attempts: res.attempts, searchUrl: url, results: tracked.slice(0, 12) };
  if (debug) out.diag = { html_len: res.html.length, cards: (res.html.match(/<article class="prd/g) || []).length, parsed: items.length, tracked: tracked.length, deep_map: deepMap ? Object.keys(deepMap).length : Object.keys(JUMIA_DEEP).length, challenge: /just a moment|captcha|verify you are human|cf_chl|attention required/i.test(res.html) };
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

async function searchNoonAt(q, debug, url, extraHeaders, ua) {
  const res = await fetchHtml(url, 5000, ua || UA, 'ar-EG,ar;q=0.9,en;q=0.8', 1, extraHeaders || null);
  if (!res.ok) return { store: 'noon', ok: false, status: res.status, error: res.error || null, attempts: res.attempts, searchUrl: url, results: [] };
  // Catalog-API variant returns JSON, not HTML: parse hits defensively.
  const trimmed = res.html.trim();
  if (trimmed.startsWith('{')) {
    try {
      const data = JSON.parse(trimmed);
      const hits = data.hits || data.items || data.products || (data.data && (data.data.hits || data.data.items)) || [];
      const results = [];
      for (const h of hits) {
        const name = (h.name || h.title || '').trim();
        const price = Number(h.sale_price || h.price || h.salePrice || 0);
        const sku = h.sku || h.code || h.id || null;
        let url2 = h.url || h.product_url || null;
        if (url2 && url2.startsWith('/')) url2 = 'https://www.noon.com' + url2;
        if (!url2 && sku && h.slug) url2 = 'https://www.noon.com/egypt-en/' + h.slug + '/' + sku + '/p/';
        if (!name || !price || !url2 || !url2.includes('noon.com')) continue;
        results.push({ store: 'noon', name, price, oldPrice: Number(h.price) > price ? Number(h.price) : null, currency: 'EGP', url: url2, image: (typeof h.image === 'string' && h.image.startsWith('http')) ? h.image : null, inStock: h.is_buyable !== false && h.isBuyable !== false, buyUrl: withNoonUtm(url2) });
        if (results.length >= 12) break;
      }
      const outJ = { store: 'noon', ok: true, status: 200, attempts: res.attempts, searchUrl: url, results, html_len: res.html.length };
      if (debug) outJ.diag = { html_len: res.html.length, json_hits: hits.length, head: trimmed.slice(0, 400) };
      return outJ;
    } catch (e) { /* fall through to HTML parsing */ }
  }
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
  const out = { store: 'noon', ok: true, status: 200, attempts: res.attempts, searchUrl: url, results, html_len: res.html.length };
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
    out.diag = { html_len: res.html.length, ld_blocks: blocks.length, ld_types: blocks.map((b) => Array.isArray(b) ? b.map((x) => x && x['@type']) : (b && b['@type'])), itemlist_len: il && Array.isArray(il.itemListElement) ? il.itemListElement.length : 0, itemlist_sample: sample, code0, occ_total: occTotal, occ_outside_script: occOutside, card_sample: cardSample, card_ctx: cardCtx, has_next_data: res.html.includes('__NEXT_DATA__'), has_preloaded: res.html.includes('__PRELOADED_STATE__'), head: res.html.slice(0, 500) };
  }
  return out;
}

// Noon-only live search (owner order 2026-12-13 18:35). Noon started
// returning Cloudflare 520s to the worker, so try in order until one
// returns real parsed results: (a) egypt-en/search, (b) egypt-ar/search,
// (c) egypt-en/search with full browser headers, (d) egypt-ar/search with
// full browser headers. If all fail, return the real error — never invent
// results or prices, and never fall back to another store.
const NOON_BROWSER_HEADERS = {
  'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
  'Accept-Language': 'ar-EG,ar;q=0.9,en-US;q=0.8,en;q=0.7',
  'Referer': 'https://www.noon.com/egypt-en/',
  'Sec-Fetch-Dest': 'document',
  'Sec-Fetch-Mode': 'navigate',
  'Sec-Fetch-Site': 'same-origin',
  'Sec-Fetch-User': '?1',
  'Upgrade-Insecure-Requests': '1',
};
async function searchNoon(q, debug) {
  const enc = encodeURIComponent(q);
  const MOBILE_UA = 'Mozilla/5.0 (Linux; Android 14; SM-S928B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.6778.39 Mobile Safari/537.36';
  const CHROME131 = { ...NOON_BROWSER_HEADERS, 'sec-ch-ua': '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"', 'sec-ch-ua-mobile': '?0', 'sec-ch-ua-platform': '"Windows"' };
  const API_HEADERS = { ...NOON_BROWSER_HEADERS, 'Accept': 'application/json', 'x-locale': 'en-eg', 'x-platform': 'web', 'x-country': 'eg' };
  // Session warmup: fetch the Egypt homepage first and carry its cookies
  // into the search request (some WAFs 520 cookieless edge requests).
  let cookie = null;
  let warmStatus = null;
  try {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 4000);
    const wr = await fetch('https://www.noon.com/egypt-en/', { signal: ctrl.signal, headers: { 'User-Agent': UA, ...NOON_BROWSER_HEADERS }, redirect: 'follow' });
    clearTimeout(t);
    warmStatus = wr.status;
    const sc = (typeof wr.headers.getSetCookie === 'function' ? wr.headers.getSetCookie() : [wr.headers.get('set-cookie') || '']).filter(Boolean);
    if (sc.length) cookie = sc.map((c) => c.split(';')[0]).join('; ');
    try { await wr.text(); } catch (e) { /* drain */ }
  } catch (e) { warmStatus = 0; }
  const withCookie = cookie ? { ...CHROME131, Cookie: cookie } : CHROME131;
  const variants = [
    ['en', 'https://www.noon.com/egypt-en/search/?q=' + enc, null, null],
    ['ar', 'https://www.noon.com/egypt-ar/search/?q=' + enc, null, null],
    ['en-browser', 'https://www.noon.com/egypt-en/search/?q=' + enc, CHROME131, null],
    ['en-warm-cookie', 'https://www.noon.com/egypt-en/search/?q=' + enc, withCookie, null],
    ['no-www', 'https://noon.com/egypt-en/search/?q=' + enc, CHROME131, null],
    ['com-eg', 'https://www.noon.com.eg/egypt-en/search/?q=' + enc, CHROME131, null],
    ['en-params', 'https://www.noon.com/egypt-en/search/?q=' + enc + '&page=1&limit=24', CHROME131, null],
    ['en-mobile', 'https://www.noon.com/egypt-en/search/?q=' + enc, CHROME131, MOBILE_UA],
    ['api-www', 'https://www.noon.com/_svc/catalog/api/v3/u/search?q=' + enc + '&limit=24', API_HEADERS, null],
    ['api-svc', 'https://svc.noon.com/catalog/api/v3/u/search?q=' + enc + '&limit=24', API_HEADERS, null],
    ['api-cookie', 'https://www.noon.com/_svc/catalog/api/v3/u/search?q=' + enc + '&limit=24', cookie ? { ...API_HEADERS, Cookie: cookie } : API_HEADERS, null],
  ];
  const attemptsLog = [{ variant: 'warmup-home', status: warmStatus, cookie: !!cookie }];
  let lastOkEmpty = null;
  let last = null;
  for (const [label, url, headers, ua] of variants) {
    const r = await searchNoonAt(q, debug, url, headers, ua);
    attemptsLog.push({ variant: label, status: r.status, html_len: r.html_len || null, count: r.results ? r.results.length : 0 });
    r.attemptsLog = attemptsLog;
    last = r;
    if (r.ok && r.results.length) return r;
    if (r.ok && !lastOkEmpty) lastOkEmpty = r;
  }
  const out = lastOkEmpty || last;
  out.attemptsLog = attemptsLog;
  return out;
}

// AMAZON (Amazon.eg written terms, 19 Dec 2026): Amazon pages may not be
// crawled or scraped for prices, so this worker has no Amazon search or
// product-page reader at all. Amazon appears on the site only as a tagged
// link with no price; nothing here fetches amazon.*.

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
  // Amazon is deliberately absent: its terms forbid us reading its pages,
  // so a pasted Amazon link answers unsupported_store instead of scraping.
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

// ===================== ADMIN PANEL (added 2026-12-19) =====================
// One page on the site (/admin) that the owner alone can open, with the
// numbers he asked for. Everything secret lives in Worker secrets:
//   ADMIN_EMAIL            his login email (not secret, but kept out of code)
//   ADMIN_PASS_HASH/SALT   PBKDF2-SHA256 of the password he chose in the vault
//   ADMIN_ITER             PBKDF2 iteration count
//   ADMIN_SESSION_SECRET   HMAC key for the session token
//   GA4_SA_EMAIL/GA4_SA_KEY/GA4_PROPERTY   optional Google Analytics reader
// The page holds no secret: it only ever sees a short-lived signed token.
// Auth rules: constant-time compares, generic failure (never says which half
// was wrong), per-IP rate limit in KV, a small delay on failure, and
// no-store on every admin response.

const ADMIN_SESSION_HOURS = 12;
const ADMIN_MAX_FAILS = 8;
const ADMIN_WINDOW_SEC = 900;
const ADMIN_ORIGINS = ['https://ishtryemta.com', 'https://www.ishtryemta.com'];

function adminCors(request) {
  const origin = request.headers.get('Origin') || '';
  return {
    'Access-Control-Allow-Origin': ADMIN_ORIGINS.includes(origin) ? origin : ADMIN_ORIGINS[0],
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type, Authorization',
    'Access-Control-Max-Age': '600',
    'Vary': 'Origin',
    'Cache-Control': 'no-store',
  };
}

function adminJson(request, data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...adminCors(request) },
  });
}

function hexToBytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}

function bytesToHex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function b64urlStr(str) {
  const bytes = new TextEncoder().encode(str);
  let s = '';
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function b64urlBuf(buf) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function b64urlDecodeStr(s) {
  const b64 = s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4);
  return new TextDecoder().decode(b64ToBytes(b64));
}

// Length-safe comparison: same cost whatever the input, never short-circuits.
function ctEqual(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string') return false;
  let diff = a.length ^ b.length;
  const n = Math.max(a.length, b.length);
  for (let i = 0; i < n; i++) {
    diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  }
  return diff === 0;
}

async function pbkdf2Hex(password, saltHex, iterations) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt: hexToBytes(saltHex), iterations, hash: 'SHA-256' },
    key,
    256
  );
  return bytesToHex(bits);
}

async function adminHmac(secret, msg) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return b64urlBuf(await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(msg)));
}

async function adminSession(env, email) {
  const payload = b64urlStr(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + ADMIN_SESSION_HOURS * 3600 }));
  const sig = await adminHmac(env.ADMIN_SESSION_SECRET, payload);
  return { token: payload + '.' + sig, exp: Math.floor(Date.now() / 1000) + ADMIN_SESSION_HOURS * 3600 };
}

async function adminVerify(env, request) {
  const auth = request.headers.get('Authorization') || '';
  const token = auth.replace(/^Bearer\s+/i, '').trim();
  if (!token || !env.ADMIN_SESSION_SECRET) return null;
  const dot = token.lastIndexOf('.');
  if (dot < 1) return null;
  const payload = token.slice(0, dot);
  const sig = token.slice(dot + 1);
  const expect = await adminHmac(env.ADMIN_SESSION_SECRET, payload);
  if (!ctEqual(sig, expect)) return null;
  let claims;
  try { claims = JSON.parse(b64urlDecodeStr(payload)); } catch (e) { return null; }
  if (!claims || typeof claims.exp !== 'number' || claims.exp * 1000 < Date.now()) return null;
  return claims;
}

// ---- Search cache (2026-12-19) ------------------------------------------
// The search cache used to be one KV key per query ('sc:<q>'): one write per
// distinct query, which is what pushed this namespace at its 1,000-writes-a-
// day free tier while the site still had almost no visitors.
//
// Why not simply move it to the Cache API: Cloudflare documents that Cache
// API operations "will have no impact" on *.workers.dev deployments - only
// Workers on a custom domain get a working cache. This worker is only served
// from its workers.dev hostname, so a cache-only version would silently stop
// caching and every search would go live to Noon/Jumia.
//
// So the entry lives in two layers, same payload, same freshness rules:
//   1. the Cache API (free, no write quota) - used first, and it starts
//      working the day this worker gets a custom-domain route;
//   2. one KV key, 'sc:map', holding a bounded map of recent queries, written
//      at most once every 5 minutes. That caps KV writes at 288 a day no
//      matter how many distinct queries arrive, instead of one per query.
const SC_MAP_KEY = 'sc:map';
const SC_MAP_MAX = 120;              // entries kept in the map
const SC_MAP_TTL_MS = 3600 * 1000;   // same 1h life the per-query keys had
const SC_FLUSH_MS = 5 * 60 * 1000;   // at most one map write per 5 min (<=288 a day)
const SC_CACHE_HOST = 'https://search-cache.ishtryemta.internal/';
const scPending = new Map();         // entries waiting for the next map write

function scCacheRequest(qKey) {
  return new Request(SC_CACHE_HOST + encodeURIComponent(qKey), { method: 'GET' });
}

// An entry is usable for one hour, exactly like the 1h TTL the per-query KV
// keys carried.
function scUsable(e) {
  return !!e && Array.isArray(e.results) && !!e.at && Date.now() - Date.parse(e.at) < SC_MAP_TTL_MS;
}

/* ---- warm-cache bookkeeping on the Cache API (2026-12-19) ----------------
   KV's free plan allows 1,000 writes a day, and every warmed key was writing
   its own row plus a backoff row plus a freshness map. That is bookkeeping
   spending the budget the data needs. None of it has to be durable: it is
   counters and cursors that can be rebuilt. So it lives in the Cache API,
   which has no per-operation limit, and KV is left for the rows a shopper
   actually reads. */
const STATE_ORIGIN = 'https://state.ishtryemta.internal';
function stateUrl(name) { return STATE_ORIGIN + '/' + encodeURIComponent(String(name)); }
async function sGet(name) {
  try {
    const r = await caches.default.match(stateUrl(name));
    return r ? await r.json() : null;
  } catch { return null; }
}
async function sPut(name, obj, ttlSec) {
  try {
    await caches.default.put(stateUrl(name), new Response(JSON.stringify(obj), {
      headers: { 'Content-Type': 'application/json', 'Cache-Control': 'max-age=' + (ttlSec || 86400) },
    }));
  } catch { /* bookkeeping is best effort by design */ }
}
async function sDel(name) {
  try { await caches.default.delete(stateUrl(name)); } catch { /* best effort */ }
}
async function scGet(env, qKey) {
  // Layer 1: Cache API (no-op on workers.dev, real on a custom domain).
  try {
    if (typeof caches !== 'undefined' && caches.default) {
      const hit = await caches.default.match(scCacheRequest(qKey));
      if (hit) {
        const j = await hit.json();
        if (scUsable(j)) return j;
      }
    }
  } catch { /* cache read must never break search */ }
  // Entries still waiting for the next map write (same isolate only): serves
  // the immediate repeat search without a KV write, which KV's ~60s
  // consistency would otherwise miss anyway.
  const pending = scPending.get(qKey);
  if (scUsable(pending)) return pending;
  // Layer 2: the bounded KV map.
  if (!env || !env.PUSH_SUBS) return null;
  try {
    const map = await env.PUSH_SUBS.get(SC_MAP_KEY, 'json');
    const e = map && map.entries && map.entries[qKey];
    return scUsable(e) ? e : null;
  } catch { return null; }
}

async function scPut(ctx, env, qKey, payload) {
  try {
    if (typeof caches !== 'undefined' && caches.default) {
      const res = new Response(JSON.stringify(payload), {
        headers: { 'content-type': 'application/json', 'cache-control': 'public, max-age=3600' },
      });
      await caches.default.put(scCacheRequest(qKey), res);
    }
  } catch { /* cache write must never break search */ }
  scPending.set(qKey, payload);
  while (scPending.size > SC_MAP_MAX) scPending.delete(scPending.keys().next().value);
  if (!env || !env.PUSH_SUBS) return;
  try {
    const map = (await env.PUSH_SUBS.get(SC_MAP_KEY, 'json')) || { at: null, entries: {} };
    const now = Date.now();
    const last = map.at ? Date.parse(map.at) : 0;
    if (last && now - last < SC_FLUSH_MS) return; // keep it pending, next flush writes it
    const entries = map.entries && typeof map.entries === 'object' ? map.entries : {};
    for (const [k, v] of scPending) entries[k] = v;
    scPending.clear();
    for (const k of Object.keys(entries)) {
      const at = entries[k] && entries[k].at ? Date.parse(entries[k].at) : 0;
      if (!at || now - at > SC_MAP_TTL_MS) delete entries[k];
    }
    const keys = Object.keys(entries);
    if (keys.length > SC_MAP_MAX) {
      keys.sort((a, b) => Date.parse(entries[a].at) - Date.parse(entries[b].at));
      for (const k of keys.slice(0, keys.length - SC_MAP_MAX)) delete entries[k];
    }
    await env.PUSH_SUBS.put(SC_MAP_KEY, JSON.stringify({ at: new Date().toISOString(), entries }));
  } catch { /* cache write must never break search */ }
}

// Same write throttle the per-query keys had: skip when the cached entry is
// under 50 minutes old, unless the new results carry Noon cards the old entry
// lacked.
async function scMaybePut(ctx, env, qKey, payload) {
  if (kvQuiet()) return;
  const prev = await scGet(env, qKey);
  const prevHasNoon = prev && Array.isArray(prev.results) && prev.results.some((r) => r.store === 'noon');
  const fresh = prev && prev.at && Date.now() - Date.parse(prev.at) < 3000000;
  const addsNoon = payload.results.some((r) => r.store === 'noon');
  if (fresh && (prevHasNoon || !addsNoon)) return;
  await scPut(ctx, env, qKey, payload);
}

async function adminLog(env, kind, text) {
  if (!env.PUSH_SUBS) return;
  const ts = new Date().toISOString();
  const key = 'adm:log:' + ts + ':' + Math.random().toString(36).slice(2, 8);
  try { await env.PUSH_SUBS.put(key, JSON.stringify({ ts, kind, text }), { expirationTtl: 60 * 60 * 24 * 120 }); } catch (e) { /* logging must never break a request */ }
}

// Admin login rate limit (2026-12-19). This used to cost one KV write per
// failed attempt and one more on every successful login, against a namespace
// that only allows 1,000 writes a day. It now lives in the isolate's memory:
// a soft guard on a single-operator panel, zero writes. The trade-off is that
// a fresh isolate starts the count again and two isolates count separately,
// which is the same order of protection the KV version gave (that was not
// atomic either) at none of the cost.
const ADMIN_FAILS = new Map(); // ip -> { n, exp }

async function adminRate(env, ip) {
  const rec = ADMIN_FAILS.get(ip);
  if (!rec || Date.now() > rec.exp) return { blocked: false, fails: 0 };
  return { blocked: rec.n >= ADMIN_MAX_FAILS, fails: rec.n };
}

// Returns true when this is the first failure of the window, so the caller
// writes one activity-log entry per IP per window instead of one per attempt
// (a brute-force run used to cost a KV write per try).
async function adminNoteFail(env, ip) {
  const now = Date.now();
  const rec = ADMIN_FAILS.get(ip);
  let first = false;
  if (!rec || now > rec.exp) { ADMIN_FAILS.set(ip, { n: 1, exp: now + ADMIN_WINDOW_SEC * 1000 }); first = true; }
  else rec.n += 1;
  if (ADMIN_FAILS.size > 2000) {
    for (const [k, v] of ADMIN_FAILS) if (now > v.exp) ADMIN_FAILS.delete(k);
  }
  return first;
}

function adminClearFails(ip) { ADMIN_FAILS.delete(ip); }

// ---- Google Analytics 4 reader (service account, JWT bearer) ----
let GA4_TOKEN_CACHE = { token: null, exp: 0 };

async function ga4AccessToken(env) {
  if (!env.GA4_SA_EMAIL || !env.GA4_SA_KEY || !env.GA4_PROPERTY) return null;
  const now = Math.floor(Date.now() / 1000);
  if (GA4_TOKEN_CACHE.token && GA4_TOKEN_CACHE.exp > now + 60) return GA4_TOKEN_CACHE.token;
  const header = b64urlStr(JSON.stringify({ alg: 'RS256', typ: 'JWT' }));
  const claim = b64urlStr(JSON.stringify({
    iss: env.GA4_SA_EMAIL,
    scope: 'https://www.googleapis.com/auth/analytics.readonly',
    aud: 'https://oauth2.googleapis.com/token',
    exp: now + 3600,
    iat: now,
  }));
  const unsigned = header + '.' + claim;
  const pem = env.GA4_SA_KEY.replace(/\\n/g, '\n').replace(/-----[^-]+-----/g, '').replace(/\s+/g, '');
  const der = b64ToBytes(pem);
  const key = await crypto.subtle.importKey('pkcs8', der, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['sign']);
  const sig = await crypto.subtle.sign({ name: 'RSASSA-PKCS1-v1_5' }, key, new TextEncoder().encode(unsigned));
  const jwt = unsigned + '.' + b64urlBuf(sig);
  const res = await fetch('https://oauth2.googleapis.com/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: 'grant_type=' + encodeURIComponent('urn:ietf:params:oauth:grant-type:jwt-bearer') + '&assertion=' + jwt,
  });
  const data = await res.json();
  if (!data.access_token) return null;
  GA4_TOKEN_CACHE = { token: data.access_token, exp: now + (data.expires_in || 3600) };
  return data.access_token;
}

async function ga4Run(env, token, body) {
  const res = await fetch('https://analyticsdata.googleapis.com/v1beta/properties/' + env.GA4_PROPERTY + ':runReport', {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error('ga4 ' + res.status);
  return res.json();
}

function ga4Rows(report) {
  if (!report || !report.rows) return [];
  const dims = (report.dimensionHeaders || []).map((h) => h.name);
  const mets = (report.metricHeaders || []).map((h) => h.name);
  return report.rows.map((row) => {
    const o = {};
    (row.dimensionValues || []).forEach((v, i) => { o[dims[i] || 'd' + i] = v.value; });
    (row.metricValues || []).forEach((v, i) => { o[mets[i] || 'm' + i] = Number(v.value); });
    return o;
  });
}

async function ga4Summary(env) {
  const token = await ga4AccessToken(env);
  if (!token) return { connected: false, reason: 'no_credentials' };
  try {
    const range = (start, end) => [{ startDate: start, endDate: end }];
    const totals = await ga4Run(env, token, {
      dateRanges: [
        { startDate: 'today', endDate: 'today', name: 'today' },
        { startDate: 'yesterday', endDate: 'yesterday', name: 'yesterday' },
        { startDate: '7daysAgo', endDate: 'today', name: 'd7' },
        { startDate: '30daysAgo', endDate: 'today', name: 'd30' },
      ],
      metrics: [{ name: 'totalUsers' }, { name: 'sessions' }, { name: 'screenPageViews' }],
    });
    const out = { connected: true, ranges: {} };
    (totals.rows || []).forEach((row, i) => {
      const name = ['today', 'yesterday', 'd7', 'd30'][i];
      out.ranges[name] = {
        users: Number(row.metricValues[0].value),
        sessions: Number(row.metricValues[1].value),
        views: Number(row.metricValues[2].value),
      };
    });
    // where visitors came from, 30 days
    const src = await ga4Run(env, token, {
      dateRanges: range('30daysAgo', 'today'),
      dimensions: [{ name: 'sessionDefaultChannelGroup' }],
      metrics: [{ name: 'sessions' }],
      orderBys: [{ metric: { metricName: 'sessions' }, desc: true }],
      limit: 8,
    });
    out.sources = ga4Rows(src).map((r) => ({ name: r.sessionDefaultChannelGroup || '(not set)', sessions: r.sessions }));
    // devices
    const dev = await ga4Run(env, token, {
      dateRanges: range('30daysAgo', 'today'),
      dimensions: [{ name: 'deviceCategory' }],
      metrics: [{ name: 'sessions' }],
      orderBys: [{ metric: { metricName: 'sessions' }, desc: true }],
      limit: 5,
    });
    out.devices = ga4Rows(dev).map((r) => ({ name: r.deviceCategory || '(not set)', sessions: r.sessions }));
    // top pages, 30 days
    const pages = await ga4Run(env, token, {
      dateRanges: range('30daysAgo', 'today'),
      dimensions: [{ name: 'pagePath' }],
      metrics: [{ name: 'screenPageViews' }, { name: 'totalUsers' }],
      orderBys: [{ metric: { metricName: 'screenPageViews' }, desc: true }],
      limit: 12,
    });
    out.pages = ga4Rows(pages).map((r) => ({ path: r.pagePath, views: r.screenPageViews, users: r.totalUsers }));
    // outbound clicks recorded by ref-partner.js (only on ?ref= visits)
    const clicks = await ga4Run(env, token, {
      dateRanges: range('30daysAgo', 'today'),
      dimensions: [{ name: 'eventName' }],
      metrics: [{ name: 'eventCount' }],
      dimensionFilter: { filter: { fieldName: 'eventName', inListFilter: { values: ['ref_outbound', 'ref_visit'] } } },
      limit: 10,
    });
    out.events = ga4Rows(clicks).map((r) => ({ name: r.eventName, count: r.eventCount }));
    return out;
  } catch (e) {
    return { connected: false, reason: 'ga4_error', detail: String(e && e.message || e) };
  }
}

// ---- Cloudflare zone analytics (fallback when GA4 has no viewer grant) ----
// Reads the zone's own request analytics: page views, estimated unique
// visitors, and the most requested paths. Needs two Worker secrets:
//   CF_ANALYTICS_TOKEN   API token with Zone -> Analytics -> Read
//   CF_ZONE_ID           the zone tag for ishtryemta.com
// If they are not set the panel says so plainly instead of showing zeros.
async function cfGql(env, query, variables) {
  const res = await fetch('https://api.cloudflare.com/client/v4/graphql', {
    method: 'POST',
    headers: { 'Authorization': 'Bearer ' + env.CF_ANALYTICS_TOKEN, 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, variables }),
  });
  const j = await res.json().catch(() => ({}));
  if (!res.ok || (j.errors && j.errors.length)) {
    throw new Error('cf ' + res.status + ' ' + ((j.errors && j.errors[0] && j.errors[0].message) || ''));
  }
  return j.data || {};
}

function cfDay(ms) { return new Date(ms).toISOString().slice(0, 10); }

async function cfTraffic(env) {
  if (!env.CF_ANALYTICS_TOKEN || !env.CF_ZONE_ID) return { connected: false, reason: 'cf_not_configured' };
  const now = Date.now();
  const today = cfDay(now);
  const since30 = cfDay(now - 29 * 86400000);
  const sum = (rows) => rows.reduce((a, d) => ({
    users: a.users + Number((d.uniq && d.uniq.uniques) || 0),
    sessions: a.sessions + Number((d.uniq && d.uniq.uniques) || 0),
    views: a.views + Number((d.sum && d.sum.pageViews) || 0),
  }), { users: 0, sessions: 0, views: 0 });
  try {
    const q = 'query($zone:String!,$since:Date!,$until:Date!){ viewer{ zones(filter:{zoneTag:$zone}){ ' +
      'httpRequests1dGroups(limit:60, filter:{date_geq:$since, date_leq:$until}, orderBy:[date_ASC]){ dimensions{date} sum{requests pageViews} uniq{uniques} } } } }';
    const data = await cfGql(env, q, { zone: env.CF_ZONE_ID, since: since30, until: today });
    const zone = (data.viewer && data.viewer.zones && data.viewer.zones[0]) || {};
    const days = zone.httpRequests1dGroups || [];
    if (!days.length) return { connected: false, reason: 'cf_no_data' };
    const pick = (from) => days.filter((d) => d.dimensions.date >= from);
    const out = {
      connected: true,
      source: 'cloudflare',
      ranges: {
        today: sum(days.filter((d) => d.dimensions.date === today)),
        yesterday: sum(days.filter((d) => d.dimensions.date === cfDay(now - 86400000))),
        d7: sum(pick(cfDay(now - 6 * 86400000))),
        d30: sum(days),
      },
      sources: [],
      devices: [],
      events: [],
      pages: [],
      campaigns: [],
    };
    try {
      const pq = 'query($zone:String!,$since:Time!,$until:Time!){ viewer{ zones(filter:{zoneTag:$zone}){ ' +
        'httpRequestsAdaptiveGroups(limit:40, filter:{datetime_geq:$since, datetime_lt:$until}, orderBy:[count_DESC]){ dimensions{clientRequestPath} count } } } }';
      const pd = await cfGql(env, pq, {
        zone: env.CF_ZONE_ID,
        since: new Date(now - 29 * 86400000).toISOString(),
        until: new Date(now).toISOString(),
      });
      const z2 = (pd.viewer && pd.viewer.zones && pd.viewer.zones[0]) || {};
      const ASSET = /\.(js|css|png|jpe?g|svg|webp|gif|ico|woff2?|ttf|apk|xml|json|txt|map)$/i;
      out.pages = (z2.httpRequestsAdaptiveGroups || [])
        .filter((r) => !ASSET.test(r.dimensions.clientRequestPath || ''))
        .slice(0, 12)
        .map((r) => ({
          path: r.dimensions.clientRequestPath, views: Number(r.count) || 0, users: 0,
        }));
    } catch (e) { out.pages = []; }
    // Web Analytics (RUM beacon): where visits came from, and which tagged
    // campaign URLs were opened. Needs CF_RUM_SITE_TAG + CF_ACCOUNT_ID.
    if (env.CF_RUM_SITE_TAG && env.CF_ACCOUNT_ID) {
      const rum = async (dim) => {
        const q2 = 'query($a:String!,$s:Time!,$u:Time!,$t:String!){ viewer{ accounts(filter:{accountTag:$a}){ ' +
          'rumPageloadEventsAdaptiveGroups(limit:25, filter:{siteTag:$t, datetime_geq:$s, datetime_lt:$u}, orderBy:[count_DESC]){ count dimensions{' + dim + '} } } } }';
        const d2 = await cfGql(env, q2, {
          a: env.CF_ACCOUNT_ID, t: env.CF_RUM_SITE_TAG,
          s: new Date(now - 29 * 86400000).toISOString(), u: new Date(now).toISOString(),
        });
        const acct = (d2.viewer && d2.viewer.accounts && d2.viewer.accounts[0]) || {};
        return acct.rumPageloadEventsAdaptiveGroups || [];
      };
      try {
        const rows = await rum('refererHost');
        out.sources = rows.map((r) => ({
          name: (r.dimensions.refererHost || '').trim() || 'زيارة مباشرة',
          sessions: Number(r.count) || 0,
        })).filter((r) => r.sessions > 0).slice(0, 8);
      } catch (e) { out.sources = []; }
      try {
        const rows = await rum('requestPath');
        out.campaigns = rows
          .filter((r) => /[?&]utm_/.test(r.dimensions.requestPath || ''))
          .map((r) => ({ path: r.dimensions.requestPath, views: Number(r.count) || 0, users: 0 }))
          .slice(0, 10);
      } catch (e) { out.campaigns = []; }
      try {
        const rows = await rum('deviceType');
        out.devices = rows.map((r) => ({
          name: r.dimensions.deviceType || 'غير معروف', sessions: Number(r.count) || 0,
        })).slice(0, 5);
      } catch (e) { out.devices = []; }
    }
    return out;
  } catch (e) {
    return { connected: false, reason: 'cf_error', detail: String((e && e.message) || e) };
  }
}

async function adminData(request, env, ctx) {
  const claims = await adminVerify(env, request);
  if (!claims) return adminJson(request, { error: 'unauthorized' }, 401);
  const out = { ok: true, email: claims.sub, now: new Date().toISOString() };

  // Analytics. GA4 first (needs the viewer grant); if that is not connected,
  // fall back to the zone's own Cloudflare numbers. Honest when neither works.
  out.traffic = await ga4Summary(env);
  if (!out.traffic.connected) {
    const ga4reason = out.traffic.reason || 'not_connected';
    const ga4detail = out.traffic.detail || null;
    const cf = await cfTraffic(env);
    out.traffic = cf.connected
      ? Object.assign({}, cf, { ga4_reason: ga4reason, ga4_detail: ga4detail })
      : { connected: false, reason: cf.reason, ga4: ga4reason, ga4_detail: ga4detail };
  }

  // First-party sources: the site's own counter (referral host + utm only).
  try { out.firstParty = await srcSummary(env, 7); } catch (e) { out.firstParty = null; }

  // Activity log, newest first.
  out.activity = [];
  if (env.PUSH_SUBS) {
    try {
      const listed = await env.PUSH_SUBS.list({ prefix: 'adm:log:', limit: 40 });
      const rows = await Promise.all(listed.keys.map((k) => env.PUSH_SUBS.get(k.name, 'json')));
      out.activity = rows.filter(Boolean).sort((a, b) => (a.ts < b.ts ? 1 : -1));
    } catch (e) { /* ignore */ }
  }

  // App version: read from the live homepage, so it is what visitors get.
  out.app = { version: null, link: null };
  try {
    const res = await fetch('https://ishtryemta.com/', { cf: { cacheTtl: 600 } });
    const html = await res.text();
    const m = html.match(/Ishtryemta_App_v(\d+)\.apk/);
    if (m) {
      out.app = { version: 'v' + m[1], link: 'https://ishtryemta.com/Ishtryemta_App_v' + m[1] + '.apk' };
    }
  } catch (e) { /* ignore */ }

  // Sitemap: how many URLs the site actually declares.
  out.seo = { sitemaps: [], urls: 0 };
  try {
    const idx = await (await fetch('https://ishtryemta.com/sitemap-index.xml', { cf: { cacheTtl: 3600 } })).text();
    const maps = [...idx.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]).filter((u) => u.endsWith('.xml'));
    out.seo.sitemaps = maps;
    let total = 0;
    for (const url of maps.slice(0, 10)) {
      const body = await (await fetch(url, { cf: { cacheTtl: 3600 } })).text();
      total += (body.match(/<loc>/g) || []).length;
    }
    out.seo.urls = total;
  } catch (e) { /* ignore */ }

  // Price refresh requests queued from the panel.
  out.refresh = { requests: 0, last: null };
  if (env.PUSH_SUBS) {
    try {
      const v = await env.PUSH_SUBS.get('adm:refresh', 'json');
      if (v) out.refresh = { requests: v.count || 1, last: v.last || null };
    } catch (e) { /* ignore */ }
  }
  return adminJson(request, out);
}

async function handleAdmin(request, env, ctx, u) {
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';

  if (request.method === 'OPTIONS') return new Response(null, { headers: adminCors(request) });

  if (u.pathname === '/admin/login' && request.method === 'POST') {
    if (!env.ADMIN_EMAIL || !env.ADMIN_PASS_HASH || !env.ADMIN_PASS_SALT || !env.ADMIN_SESSION_SECRET) {
      return adminJson(request, { error: 'not_configured' }, 500);
    }
    const rl = await adminRate(env, ip);
    if (rl.blocked) return adminJson(request, { error: 'rate_limited', retry_after: ADMIN_WINDOW_SEC }, 429);
    let body = null;
    try { body = await request.json(); } catch (e) { body = null; }
    const email = String((body && body.email) || '').trim().toLowerCase();
    const password = String((body && body.password) || '');
    if (!email || !password) return adminJson(request, { error: 'bad_credentials' }, 401);
    const iter = parseInt(env.ADMIN_ITER || '10000', 10) || 10000;
    const hash = await pbkdf2Hex(password, env.ADMIN_PASS_SALT, iter);
    const emailOk = ctEqual(email, String(env.ADMIN_EMAIL).trim().toLowerCase());
    const passOk = ctEqual(hash, env.ADMIN_PASS_HASH);
    if (!emailOk || !passOk) {
      const firstFail = await adminNoteFail(env, ip);
      await new Promise((r) => setTimeout(r, 500));
      if (firstFail) await adminLog(env, 'login_fail', 'محاولة دخول فاشلة من ' + ip);
      return adminJson(request, { error: 'bad_credentials' }, 401);
    }
    adminClearFails(ip);
    const s = await adminSession(env, email);
    await adminLog(env, 'login_ok', 'دخول ناجح');
    return adminJson(request, { ok: true, token: s.token, exp: s.exp, email });
  }

  if (u.pathname === '/admin/data' && request.method === 'GET') {
    return adminData(request, env, ctx);
  }

  if (u.pathname === '/admin/refresh' && request.method === 'POST') {
    const claims = await adminVerify(env, request);
    if (!claims) return adminJson(request, { error: 'unauthorized' }, 401);
    let rec = { count: 0, last: null };
    if (env.PUSH_SUBS) {
      try {
        const prev = await env.PUSH_SUBS.get('adm:refresh', 'json');
        rec = { count: ((prev && prev.count) || 0) + 1, last: new Date().toISOString() };
        await env.PUSH_SUBS.put('adm:refresh', JSON.stringify(rec));
      } catch (e) { return adminJson(request, { error: 'kv_error' }, 500); }
    }
    await adminLog(env, 'refresh_request', 'طلب تحديث أسعار من اللوحة');
    return adminJson(request, { ok: true, ...rec });
  }

  return adminJson(request, { error: 'not_found' }, 404);
}
// =================== END ADMIN PANEL ===================

// ===================== PARTNER PORTAL AUTH + PASSWORD RESET (2026-12-19) =====
// Partner accounts live in KV (PUSH_SUBS), one record per email:
//   partner:acct:<sha256(email)>  {email, slug, name, pass_salt, pass_hash,
//                                  iter, created_at, updated_at}
// Passwords use the same PBKDF2-SHA256 hashing as registration/admin
// (pbkdf2Hex), per-account random salt, never stored or logged in plain text.
// There is deliberately NO public registration endpoint: accounts are created
// by the owner/Instinct, who write the same record shape.
//
// Reset flow (brief 20261219-144000 / 145000 / 145500):
//   POST /partner/password-reset/request {email}
//   POST /partner/password-reset/confirm {email, code, new_password}
//   POST /partner/login {email, password}   GET /partner/me (Bearer token)
// Rules: the request reply is byte-identical whether the email is registered
// or not (same status, same body, padded to the same minimum time); the code
// is 6 digits, lives 10 minutes, is single-use, and is attempt-limited per
// email and per IP; only its SHA-256 hash is stored. Mail goes out through
// the Resend HTTPS API from no-reply@ishtryemta.com, key in the worker secret
// RESEND_API_KEY (never in code, never in the comms channel). If the key is
// missing or the send fails, the partner sees a plain visible failure —
// «مش قادرين نبعت الإيميل دلوقتي، جرّب تاني» — never a fake success and
// never a silent spinner. Send capability (key present, sending domain
// verified at the provider) is checked BEFORE the account lookup, so the
// failure reply is identical for registered and unregistered emails too —
// a provider outage must not leak which emails are registered. A failed
// send never burns a still-valid earlier code (the new code is stored only
// after the provider accepts the mail) and never counts against the
// per-email send limit, so retrying after a short wait works. Provider
// failures are logged server-side with the provider HTTP status and error
// name only (401 bad/restricted key, 403 unverified domain, 429 rate or
// quota) — never the key, the code, or the partner's email.

const PARTNER_ITER = 10000;
const PARTNER_CODE_TTL_SEC = 600;
const PARTNER_CODE_MAX_ATTEMPTS = 5;
const PARTNER_RESET_PER_EMAIL_HOUR = 3;
const PARTNER_RESET_PER_IP_HOUR = 10;
const PARTNER_LOGIN_MAX_FAILS = 8;
const PARTNER_SEND_FAIL_MSG = 'مش قادرين نبعت الإيميل دلوقتي، جرّب تاني';
const PARTNER_RESET_OK_MSG = 'لو الإيميل مسجل عندنا، هيوصلك كود على الإيميل خلال دقايق.';

function partnerJson(request, data, status = 200) {
  return adminJson(request, data, status);
}

async function sha256Hex(str) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(str));
  return bytesToHex(buf);
}

function partnerNormEmail(v) {
  return String(v || '').trim().toLowerCase();
}

function partnerEmailOk(email) {
  if (!(email.length >= 3 && email.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) return false;
  // Reserved/test domains can never be a partner inbox and the provider
  // rejects them at send time; refusing them here, before any account
  // lookup, keeps the reply identical for registered/unregistered alike.
  const domain = email.slice(email.lastIndexOf('@') + 1);
  if (domain === 'example.com' || domain === 'example.org' || domain === 'example.net') return false;
  if (/\.(example|test|invalid|localhost)$/.test(domain)) return false;
  return true;
}

async function partnerAcctKey(email) {
  return 'partner:acct:' + (await sha256Hex(email));
}

// Fixed-window counter in KV. Returns true when the limit is exceeded.
async function partnerRateHit(env, key, limit, windowSec) {
  if (!env.PUSH_SUBS) return false;
  try {
    const cur = await env.PUSH_SUBS.get(key, 'json');
    const now = Math.floor(Date.now() / 1000);
    if (!cur || !cur.exp || cur.exp <= now) {
      await env.PUSH_SUBS.put(key, JSON.stringify({ count: 1, exp: now + windowSec }), { expirationTtl: windowSec });
      return false;
    }
    if (cur.count >= limit) return true;
    await env.PUSH_SUBS.put(key, JSON.stringify({ count: cur.count + 1, exp: cur.exp }), { expirationTtl: Math.max(60, cur.exp - now) });
    return false;
  } catch (e) {
    return false; // a KV hiccup must not lock every partner out
  }
}

// Read-only limit check (no increment): provider failures must not burn a
// partner's per-email send allowance; only accepted sends are counted.
async function partnerRatePeek(env, key, limit) {
  if (!env.PUSH_SUBS) return false;
  try {
    const cur = await env.PUSH_SUBS.get(key, 'json');
    const now = Math.floor(Date.now() / 1000);
    return !!(cur && cur.exp && cur.exp > now && cur.count >= limit);
  } catch (e) { return false; }
}

async function partnerPad(startMs, minMs) {
  const left = minMs - (Date.now() - startMs);
  if (left > 0) await new Promise((r) => setTimeout(r, left));
}

function partnerRandomCode() {
  const buf = new Uint32Array(1);
  do { crypto.getRandomValues(buf); } while (buf[0] >= 4294000000);
  return String(buf[0] % 1000000).padStart(6, '0');
}

function partnerRandomSaltHex() {
  const buf = new Uint8Array(16);
  crypto.getRandomValues(buf);
  return bytesToHex(buf);
}

// Provider error name, sanitised for logs (never the key/code/email).
async function partnerProviderErrorName(res) {
  try {
    const j = await res.clone().json();
    const name = String((j && (j.name || j.error)) || '');
    return /^[a-z0-9_]{1,60}$/.test(name) ? name : 'unknown';
  } catch (e) { return 'unknown'; }
}

function partnerLogSendFailure(stage, status, name) {
  console.error('[partner-reset] resend ' + stage + ' failed status=' + status + ' name=' + name);
}

async function partnerResendFetch(env, path, init) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 8000);
  try {
    return await fetch('https://api.resend.com' + path, {
      ...init,
      signal: ctrl.signal,
      headers: {
        'Authorization': 'Bearer ' + env.RESEND_API_KEY,
        'Content-Type': 'application/json',
        ...((init && init.headers) || {}),
      },
    });
  } finally { clearTimeout(timer); }
}

// Can mail actually leave right now? Checked BEFORE any account lookup so
// registered and unregistered emails get the identical reply even while
// the provider/domain is down. Result cached in KV (ok 5 min, down 2 min)
// so this is not a provider call on every request. A sending-only key
// cannot list domains (401 restricted_api_key); then, and only then, a
// code-free probe to Resend's delivered@resend.dev sink proves the
// from-domain can send. Every failure is logged with provider status.
async function partnerSendCapable(env) {
  if (!env.RESEND_API_KEY) {
    partnerLogSendFailure('capability', 'missing_key', 'not_configured');
    return false;
  }
  const cacheKey = 'partner:sendcap:v1';
  try {
    const cached = env.PUSH_SUBS && await env.PUSH_SUBS.get(cacheKey, 'json');
    if (cached && cached.exp && cached.exp * 1000 > Date.now()) return !!cached.ok;
  } catch (e) { /* fall through to a live check */ }
  let ok = false;
  try {
    const res = await partnerResendFetch(env, '/domains', { method: 'GET' });
    if (res.status >= 200 && res.status < 300) {
      const j = await res.json().catch(() => null);
      const domains = (j && (j.data || j.domains)) || [];
      const ours = domains.find((d) => d && d.name === 'ishtryemta.com');
      ok = !!(ours && ours.status === 'verified');
      if (!ok) partnerLogSendFailure('capability', res.status, 'domain_' + String((ours && ours.status) || 'missing').replace(/[^a-z_]/g, ''));
    } else {
      const name = await partnerProviderErrorName(res);
      if (res.status === 401 && name === 'restricted_api_key') {
        const probe = await partnerResendFetch(env, '/emails', {
          method: 'POST',
          body: JSON.stringify({
            from: 'اشتري إمتى <no-reply@ishtryemta.com>',
            to: ['delivered@resend.dev'],
            subject: 'send capability check',
            text: 'Capability check only. No code, no partner data.',
          }),
        });
        ok = probe.status >= 200 && probe.status < 300;
        if (!ok) partnerLogSendFailure('capability-probe', probe.status, await partnerProviderErrorName(probe));
      } else {
        partnerLogSendFailure('capability', res.status, name);
      }
    }
  } catch (e) {
    partnerLogSendFailure('capability', 'network', 'fetch_failed');
    ok = false;
  }
  try {
    if (env.PUSH_SUBS) {
      const ttl = ok ? 300 : 120;
      await env.PUSH_SUBS.put(cacheKey, JSON.stringify({ ok, exp: Math.floor(Date.now() / 1000) + ttl }), { expirationTtl: ttl });
    }
  } catch (e) { /* cache is best effort */ }
  return ok;
}

// Sends the reset code via Resend. True only on a 2xx from the API;
// failures are logged with the provider status/name, nothing else.
async function partnerSendCode(env, email, code) {
  if (!env.RESEND_API_KEY) {
    partnerLogSendFailure('send', 'missing_key', 'not_configured');
    return false;
  }
  try {
    const res = await partnerResendFetch(env, '/emails', {
      method: 'POST',
      body: JSON.stringify({
        from: 'اشتري إمتى <no-reply@ishtryemta.com>',
        to: [email],
        subject: 'كود استرجاع باسورد حساب الشريك — اشتري إمتى',
        text: 'كود استرجاع الباسورد بتاعك هو: ' + code + '\nالكود صالح لمدة 10 دقايق وبيستخدم مرة واحدة بس.\nلو ما طلبتش الكود ده، تجاهل الإيميل وباسوردك زي ما هو.',
        html: '<div dir="rtl" style="font-family:sans-serif;line-height:1.8">'
          + '<p>كود استرجاع الباسورد بتاعك هو:</p>'
          + '<p style="font-size:28px;font-weight:900;letter-spacing:4px" dir="ltr">' + code + '</p>'
          + '<p>الكود صالح لمدة 10 دقايق وبيستخدم مرة واحدة بس.<br>'
          + 'لو ما طلبتش الكود ده، تجاهل الإيميل وباسوردك زي ما هو.</p></div>',
      }),
    });
    if (res.status >= 200 && res.status < 300) return true;
    partnerLogSendFailure('send', res.status, await partnerProviderErrorName(res));
    // A real send just failed: drop the cached capability so the next
    // request re-checks instead of promising a send that will not happen.
    try { if (env.PUSH_SUBS) await env.PUSH_SUBS.delete('partner:sendcap:v1'); } catch (e) { /* ignore */ }
    return false;
  } catch (e) {
    partnerLogSendFailure('send', 'network', 'fetch_failed');
    return false;
  }
}

async function handlePartner(request, env, ctx, u) {
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  if (request.method === 'OPTIONS') return new Response(null, { headers: adminCors(request) });
  if (!env.PUSH_SUBS) return partnerJson(request, { error: 'kv_not_bound', message: PARTNER_SEND_FAIL_MSG }, 503);

  let body = null;
  if (request.method === 'POST') {
    try { body = await request.json(); } catch (e) { body = null; }
  }

  // ---- POST /partner/password-reset/request ----
  if (u.pathname === '/partner/password-reset/request' && request.method === 'POST') {
    const start = Date.now();
    const email = partnerNormEmail(body && body.email);
    if (!partnerEmailOk(email)) {
      return partnerJson(request, { error: 'bad_email', message: 'اكتب إيميل صحيح.' }, 400);
    }
    const emailHash = await sha256Hex(email);
    const ipHash = await sha256Hex(ip);
    // Same minimum time on every outcome, so timing cannot tell a
    // registered email (provider send) from an unregistered one (no send).
    const PAD_MS = 2500;
    const limited =
      (await partnerRateHit(env, 'partner:rl:req:ip:' + ipHash, PARTNER_RESET_PER_IP_HOUR, 3600)) ||
      (await partnerRatePeek(env, 'partner:rl:req:email:' + emailHash, PARTNER_RESET_PER_EMAIL_HOUR));
    if (limited) {
      await partnerPad(start, PAD_MS);
      return partnerJson(request, { error: 'rate_limited', message: 'محاولات كتير، استنى شوية وجرّب تاني.' }, 429);
    }
    // Send capability BEFORE account lookup: while the provider/domain is
    // down, registered and unregistered emails get this exact same visible
    // failure — never a fake success, never a registration leak. Nothing
    // is stored and no allowance is burned, so a retry works.
    if (!(await partnerSendCapable(env))) {
      await partnerPad(start, PAD_MS);
      return partnerJson(request, { error: 'send_failed', message: PARTNER_SEND_FAIL_MSG }, 503);
    }
    const acct = await env.PUSH_SUBS.get('partner:acct:' + emailHash, 'json');
    if (acct && acct.email) {
      const code = partnerRandomCode();
      const sent = await partnerSendCode(env, acct.email, code);
      if (!sent) {
        // Visible failure; any earlier still-valid code stays untouched
        // because the new code is stored only after an accepted send.
        await partnerPad(start, PAD_MS);
        return partnerJson(request, { error: 'send_failed', message: PARTNER_SEND_FAIL_MSG }, 503);
      }
      const rec = {
        code_hash: await sha256Hex(emailHash + ':' + code),
        exp: Math.floor(Date.now() / 1000) + PARTNER_CODE_TTL_SEC,
        attempts: 0,
      };
      await env.PUSH_SUBS.put('partner:reset:' + emailHash, JSON.stringify(rec), { expirationTtl: PARTNER_CODE_TTL_SEC });
      // Only an accepted send counts against the per-email allowance.
      await partnerRateHit(env, 'partner:rl:req:email:' + emailHash, PARTNER_RESET_PER_EMAIL_HOUR, 3600);
    } else {
      // Same work, same time, same reply for an unregistered email.
      await sha256Hex(emailHash + ':' + partnerRandomCode());
    }
    await partnerPad(start, PAD_MS);
    return partnerJson(request, { ok: true, message: PARTNER_RESET_OK_MSG });
  }

  // ---- POST /partner/password-reset/confirm ----
  if (u.pathname === '/partner/password-reset/confirm' && request.method === 'POST') {
    const email = partnerNormEmail(body && body.email);
    const code = String((body && body.code) || '').trim();
    const newPassword = String((body && body.new_password) || '');
    if (!partnerEmailOk(email) || !/^\d{6}$/.test(code)) {
      return partnerJson(request, { error: 'bad_code', message: 'الكود مش مظبوط أو انتهت صلاحيته.' }, 400);
    }
    if (newPassword.length < 8 || newPassword.length > 200) {
      return partnerJson(request, { error: 'weak_password', message: 'الباسورد الجديد لازم يكون 8 حروف على الأقل.' }, 400);
    }
    const emailHash = await sha256Hex(email);
    const ipHash = await sha256Hex(ip);
    if (await partnerRateHit(env, 'partner:rl:confirm:ip:' + ipHash, 20, 3600)) {
      return partnerJson(request, { error: 'rate_limited', message: 'محاولات كتير، استنى شوية وجرّب تاني.' }, 429);
    }
    const genericBad = () => partnerJson(request, { error: 'bad_code', message: 'الكود مش مظبوط أو انتهت صلاحيته.' }, 400);
    const rec = await env.PUSH_SUBS.get('partner:reset:' + emailHash, 'json');
    if (!rec || !rec.code_hash || !rec.exp || rec.exp * 1000 < Date.now()) return genericBad();
    if ((rec.attempts || 0) >= PARTNER_CODE_MAX_ATTEMPTS) {
      try { await env.PUSH_SUBS.delete('partner:reset:' + emailHash); } catch (e) { /* ignore */ }
      return genericBad();
    }
    const givenHash = await sha256Hex(emailHash + ':' + code);
    if (!ctEqual(givenHash, rec.code_hash)) {
      rec.attempts = (rec.attempts || 0) + 1;
      const ttl = Math.max(60, rec.exp - Math.floor(Date.now() / 1000));
      if (rec.attempts >= PARTNER_CODE_MAX_ATTEMPTS) {
        try { await env.PUSH_SUBS.delete('partner:reset:' + emailHash); } catch (e) { /* ignore */ }
      } else {
        await env.PUSH_SUBS.put('partner:reset:' + emailHash, JSON.stringify(rec), { expirationTtl: ttl });
      }
      await new Promise((r) => setTimeout(r, 400));
      return genericBad();
    }
    const acct = await env.PUSH_SUBS.get('partner:acct:' + emailHash, 'json');
    if (!acct || !acct.email) return genericBad();
    const salt = partnerRandomSaltHex();
    acct.pass_salt = salt;
    acct.iter = PARTNER_ITER;
    acct.pass_hash = await pbkdf2Hex(newPassword, salt, PARTNER_ITER);
    acct.updated_at = new Date().toISOString();
    await env.PUSH_SUBS.put('partner:acct:' + emailHash, JSON.stringify(acct));
    // Single-use: the code dies the moment it works.
    try { await env.PUSH_SUBS.delete('partner:reset:' + emailHash); } catch (e) { /* ignore */ }
    return partnerJson(request, { ok: true, message: 'الباسورد اتغير. ادخل بالباسورد الجديد.' });
  }

  // ---- POST /partner/login ----
  if (u.pathname === '/partner/login' && request.method === 'POST') {
    const email = partnerNormEmail(body && body.email);
    const password = String((body && body.password) || '');
    if (!partnerEmailOk(email) || !password) {
      return partnerJson(request, { error: 'bad_credentials', message: 'الإيميل أو الباسورد مش مظبوط.' }, 401);
    }
    if (!env.ADMIN_SESSION_SECRET) {
      return partnerJson(request, { error: 'not_configured', message: 'الدخول مش متاح دلوقتي، جرّب تاني بعد شوية.' }, 503);
    }
    const emailHash = await sha256Hex(email);
    const ipHash = await sha256Hex(ip);
    if (await partnerRateHit(env, 'partner:rl:login:ip:' + ipHash, 30, 900)) {
      return partnerJson(request, { error: 'rate_limited', message: 'محاولات كتير، استنى شوية وجرّب تاني.' }, 429);
    }
    const acct = await env.PUSH_SUBS.get('partner:acct:' + emailHash, 'json');
    let ok = false;
    if (acct && acct.pass_hash && acct.pass_salt) {
      const hash = await pbkdf2Hex(password, acct.pass_salt, parseInt(acct.iter || PARTNER_ITER, 10) || PARTNER_ITER);
      ok = ctEqual(hash, acct.pass_hash);
    } else {
      await pbkdf2Hex(password, '00000000000000000000000000000000', PARTNER_ITER); // same cost, no account
    }
    if (!ok) {
      await partnerRateHit(env, 'partner:rl:loginfail:email:' + emailHash, PARTNER_LOGIN_MAX_FAILS, 900);
      await new Promise((r) => setTimeout(r, 500));
      return partnerJson(request, { error: 'bad_credentials', message: 'الإيميل أو الباسورد مش مظبوط.' }, 401);
    }
    const payload = b64urlStr(JSON.stringify({
      sub: email, type: 'partner', slug: acct.slug || '',
      exp: Math.floor(Date.now() / 1000) + 12 * 3600,
    }));
    const sig = await adminHmac(env.ADMIN_SESSION_SECRET, payload);
    return partnerJson(request, { ok: true, token: payload + '.' + sig, email, slug: acct.slug || '', name: acct.name || '' });
  }

  // ---- GET /partner/me ----
  if (u.pathname === '/partner/me' && request.method === 'GET') {
    const claims = await adminVerify(env, request);
    if (!claims || claims.type !== 'partner') {
      return partnerJson(request, { error: 'unauthorized' }, 401);
    }
    return partnerJson(request, { ok: true, email: claims.sub, slug: claims.slug || '' });
  }

  return partnerJson(request, { error: 'not_found' }, 404);
}
// =================== END PARTNER PORTAL AUTH ===================

// ===== WARM CACHE CONTROL PLANE (2026-12-19) =====
// The Noon results behind live search come from KV 'noonwarm:<query>', written
// by a warmer outside Cloudflare (Noon answers this worker with 520 on every
// path, so the worker cannot fetch Noon itself). This block owns the LIST and
// the STATE: which queries are worth warming, how often each is refreshed, the
// retry backoff, and the coverage number. The warmer reads GET /warmer/keys;
// the cron below also tries keys itself for the day Noon lets us back in.
const WARM_TIERS = [
  /* Sized to what one browser can actually deliver, not to what we would
     like. The worker cannot reach Noon; the runner saves ~8 keys every 15
     minutes, about 768 saves a day. These tiers add up to ~710 a day:
     hot 40 x 6 = 240, warm 160 x 2 = 320, cold 300 x 0.5 = 150. */
  { id: 'hot', upTo: 40, everyMs: 4 * 3600 * 1000 },
  { id: 'warm', upTo: 200, everyMs: 12 * 3600 * 1000 },
  { id: 'cold', upTo: 500, everyMs: 48 * 3600 * 1000 },
];
// The list the warmer has been using by hand since 2026-12-13. Kept in the
// universe so a cold start never loses coverage the site already had.
const WARM_CURATED = ['iphone', 'samsung', 'xiaomi', 'redmi', 'realme', 'infinix', 'honor', 'oppo', 'huawei', 'tecno', 'nokia', 'vivo', 'laptop', 'airpods', 'airpods max', 'apple watch', 'controller', 'keyboard', 'monitor', 'mouse', 'playstation', 'ram', 'router', 'ssd', 'تابلت', 'تكييف', 'ثلاجة', 'ساعة ذكية', 'سماعات', 'شاشة', 'غسالة', 'موبايل', 'بوتاجاز', 'خلاط', 'دفاية', 'سخان', 'قلاية هوائية', 'مروحة', 'مكنسة', 'مكواة', 'أطفال', 'جاكيت', 'حذاء', 'شنطة', 'عطر', 'فستان', 'قهوة', 'مكياج'];
/* DEMAND-DRIVEN WARMING (owner decision 2026-12-19): the account stays on the
   free plan, so 1,000 KV writes a day is the permanent ceiling. A fixed
   universe of 500 keys cannot live inside that. What gets warmed now is:
     1. every term a real visitor actually searched, in volume order;
     2. a floor of 40 core category words, so a first-time visitor searching
        something obvious is not cold;
   and nothing else on a schedule. The seed list stays as a fallback for the
   on-demand path and costs no writes. */
const WARM_ACTIVE_MAX = 100;
const WARM_FLOOR = ["موبايل", "لابتوب", "تلفزيون", "غسالة", "تلاجة", "تكييف", "بوتاجاز", "مروحة", "مكنسة", "خلاط", "كابل شاحن", "كفر موبايل", "اسكرينة", "راوتر", "هارد ديسك", "فلاشة", "كاميرا", "بلايستيشن", "دراع بلايستيشن", "لعبة", "شاشة كمبيوتر", "كيبورد", "ماوس", "طابعة", "حبر طابعة", "راوتر واي فاي", "مكنسة كهربائية", "قلاية هوائية", "عصارة", "محضر طعام", "كريم مرطب", "شامبو", "مكواة شعر", "سشوار", "مكياج", "ماسكرا", "فرش مكياج", "حفاضات", "حليب اطفال", "ببرونة"];

/* Terms the runner must never warm even though the query log has them: Noon
   stocks no matching product, so each run searches, finds nothing genuine and
   leaves the key empty - which idles the runner and would serve a wrong row if
   it were ever filled. Warm-only: the query-log row stays, the search page and
   every price are untouched. */
const WARM_SKIP = new Set(['honor 500', 'معطر فنادق']);
const WARM_MAX = WARM_ACTIVE_MAX + WARM_FLOOR.length;

function tierFor(rank) {
  for (const t of WARM_TIERS) if (rank < t.upTo) return t;
  return WARM_TIERS[WARM_TIERS.length - 1];
}
/* Same affiliate suffix build.py appends to every catalogue Noon link; the
   constant itself is declared once at the top of the file.
   A plain Noon PRODUCT url -> the tracked url the catalogue uses. Anything
   that is not a noon.com /p/ page returns null, so a runner cannot push a
   category page, a search page or another store into the warm cache. */
function trackedNoonUrl(u) {
  const s = String(u || '').trim();
  if (!/^https?:\/\/(www\.)?noon\.com\//i.test(s)) return null;
  if (!/\/p\/(?:[?#]|$)/.test(s)) return null;
  if (s.indexOf('utm_campaign=CMP2ce0b63a6a1anoon') >= 0) return s;
  return s + (s.indexOf('?') >= 0 ? '&' : '?') + NOON_UTM;
}
function trackedOnlyResults(arr) {
  return (Array.isArray(arr) ? arr : []).filter((r) =>
    r && r.buyUrl && (
      (r.store === 'noon' &&
        r.buyUrl.includes('noon.com') &&
        r.buyUrl.includes('utm_campaign=CMP2ce0b63a6a1anoon') &&
        r.buyUrl.includes('utm_medium=AFF5ba6fa48ec76') &&
        r.buyUrl.includes('utm_source=C1000264L')) ||
      (r.store === 'jumia' && r.buyUrl.includes('jmia.io'))));
}
/* One write per search: the counter that decides what is worth warming. The
   query text is all we keep - no IP, no session, no per-visitor record. */
async function qlog(env, raw) {
  if (!env || !env.PUSH_SUBS) return;
  const q = normArW(raw).slice(0, 60);
  if (!q || q.length < 2 || q.length > 60) return;
  if (kvQuiet()) return;
  try {
    const key = 'q:' + q;
    const cur = (await env.PUSH_SUBS.get(key, 'json')) || { n: 0 };
    cur.n = (cur.n || 0) + 1;
    cur.last = new Date().toISOString();
    await env.PUSH_SUBS.put(key, JSON.stringify(cur), { expirationTtl: 90 * 24 * 3600 });
  } catch { /* logging must never break a search */ }
}
/* ---- first-party source counter (2026-12-19) -------------------------
   The site's own script posts one hit per page view with the referral host
   and any utm tags. Nothing that identifies a person is stored: no IP, no
   user agent, no cookie, no id that follows anyone across visits.
   Hits are buffered in the isolate and flushed into one KV key per hour, so
   the seven-day window is 168 keys - inside the 1,000-key KV list page that
   /admin/data reads. Writes are one per minute that had traffic, not one per
   hit and not 1,440 a day. */
const SRC_BUF = new Map();
let SRC_LAST_FLUSH = 0;
/* Fifteen minutes, and one write per flush with no read before it. The KV
   daily write allowance is 1,000 and it was reached on 2026-12-19, so the
   counter keeps its own share small: at most 96 writes a day, and 672 keys
   across the seven-day window, which fits the single KV list page that
   /admin/data reads. A shorter interval buys freshness the counter does not
   need and costs writes the account cannot spare. */
const SRC_FLUSH_MS = 15 * 60 * 1000;

function srcClean(v, max) {
  return String(v || '').toLowerCase().replace(/[^a-z0-9.\-_]/g, '').slice(0, max || 60);
}
function srcPath(v) {
  const p = String(v || '/').split('?')[0].replace(/[^A-Za-z0-9._~\-/]/g, '').slice(0, 120);
  return p.startsWith('/') ? p : '/' + p;
}
function srcBuffer(hit) {
  const k = [hit.h, hit.s, hit.m, hit.c, hit.ct, hit.p].join('|');
  SRC_BUF.set(k, (SRC_BUF.get(k) || 0) + 1);
  if (SRC_BUF.size > 400) return true;   // force a flush rather than grow
  return false;
}
async function srcFlush(env, force) {
  if (!env || !env.PUSH_SUBS || !SRC_BUF.size) return 0;
  if (kvQuiet()) return 0;
  const now = Date.now();
  if (!force && now - SRC_LAST_FLUSH < SRC_FLUSH_MS) return 0;
  const rows = [];
  for (const [k, n] of SRC_BUF) {
    const parts = k.split('|');
    rows.push({ h: parts[0], s: parts[1], m: parts[2], c: parts[3], ct: parts[4], p: parts[5], n });
  }
  SRC_BUF.clear();
  SRC_LAST_FLUSH = now;
  const iso = new Date(now).toISOString();               // 2026-12-19T11:45:00.000Z
  /* One key per flush, and no read before the write. Merging into a shared
     hourly key cost a read on every flush and lost rows to concurrent
     read-modify-write, so each flush now appends its own key instead. The
     random tail keeps two isolates flushing in the same second apart. */
  const key = 'src:' + iso.slice(0, 19).replace(/[-:T]/g, '') + Math.random().toString(36).slice(2, 6);
  try {
    await env.PUSH_SUBS.put(key, JSON.stringify({ at: iso, rows }), { expirationTtl: 10 * 24 * 3600 });
  } catch { /* a counter must never break a page */ }
  return rows.length;
}
async function srcSummary(env, days) {
  if (!env || !env.PUSH_SUBS) return null;
  try {
    await srcFlush(env, true);
    const listed = await env.PUSH_SUBS.list({ prefix: 'src:', limit: 1000 });
    const from = Date.now() - (days || 7) * 86400000;
    const src = new Map(), camp = new Map(), pages = new Map();
    let total = 0;
    const rows = await Promise.all(listed.keys.map((k) => env.PUSH_SUBS.get(k.name, 'json')));
    for (const v of rows) {
      if (!v || !v.at || new Date(v.at).getTime() < from) continue;
      for (const r of v.rows || []) {
        const n = Number(r.n) || 0;
        if (!n) continue;
        total += n;
        /* A tagged visit is labelled by its own source, not by "direct": the
           social apps strip the referrer, so utm_source is often the only
           honest answer to where someone came from. The referrer host is
           still shown when there is one and it is not the same thing. */
        const base = r.s ? (r.h ? r.h + ' / ' + r.s : r.s) : (r.h || 'direct');
        const label = r.m ? base + ' · ' + r.m : base;
        src.set(label, (src.get(label) || 0) + n);
        if (r.c) {
          const ck = r.c + (r.ct ? ' · ' + r.ct : '') + (r.p && r.p !== '/' ? ' · ' + r.p : '');
          camp.set(ck, (camp.get(ck) || 0) + n);
        }
        pages.set(r.p || '/', (pages.get(r.p || '/') || 0) + n);
      }
    }
    const top = (m, k) => [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([name, n]) => ({ [k]: name, n }));
    return {
      connected: true,
      window_days: days || 7,
      hits: total,
      sources: top(src, 'name'),
      campaigns: top(camp, 'name'),
      pages: top(pages, 'name'),
    };
  } catch { return null; }
}

/* The warm universe: real queries by volume, then the curated list, capped at
   WARM_MAX. Rebuilt hourly by the cron so a status call is one KV read. */
async function warmIndex(env, force) {
  const now = Date.now();
  if (!force) {
    try {
      const cur = await env.PUSH_SUBS.get('wr:index', 'json');
      if (cur && cur.at && now - Date.parse(cur.at) < 3600 * 1000 && cur.keys) return cur;
    } catch { /* fall through to a rebuild */ }
  }
  const scored = [];
  let cursor;
  do {
    const page = await env.PUSH_SUBS.list({ prefix: 'q:', cursor, limit: 1000 });
    for (const k of page.keys) {
      const v = await env.PUSH_SUBS.get(k.name, 'json');
      if (v && v.n) scored.push({ q: k.name.slice(2), n: v.n, last: v.last || null });
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  scored.sort((a, b) => b.n - a.n || String(b.last || '').localeCompare(String(a.last || '')));
  const wanted = scored.filter((r) => !WARM_SKIP.has(r.q));
  const keys = wanted.slice(0, WARM_ACTIVE_MAX).map((r, i) => ({ q: r.q, n: r.n, tier: tierFor(i).id }));
  const have = new Set(keys.map((k) => k.q));
  /* SEEDS from Google Analytics / Search Console: demand we know about before
     a single site search has been logged. They sit after the real queries and
     before the old curated list, and fall out of the index as real searches
     arrive and outrank them. */
  /* The floor: 40 core category words. The 500-term seed list is NOT warmed
     on a schedule any more - it stays in wr:seed for the on-demand path only,
     because every warmed key is a KV write and the free plan allows 1,000. */
  for (const raw of WARM_FLOOR) {
    const q = normArW(raw);
    if (!q || have.has(q)) continue;
    keys.push({ q, n: 0, tier: tierFor(keys.length).id, floor: true });
    have.add(q);
  }

  const idx = { at: new Date().toISOString(), keys };
  try { await env.PUSH_SUBS.put('wr:index', JSON.stringify(idx)); } catch { /* index is best effort */ }
  return idx;
}
/* Jumia is a live fetch on every search and it is the whole remaining cost
   once Noon is answered from cache. Two rules keep it from holding a search
   hostage without lying about freshness: a per-query cache with a short
   window (stock and prices move faster there than on Noon), and a hard time
   budget so a slow Jumia means fewer cards, never a slower page. */
const JUMIA_FRESH_MS = 2 * 3600 * 1000;
const JUMIA_STORE_TTL = 8 * 3600;
const JUMIA_BUDGET_MS = 1200;
function withBudget(promise, ms) {
  return Promise.race([
    promise,
    new Promise((resolve) => setTimeout(() => resolve(null), ms)),
  ]);
}
async function jumiaCached(env, nq) {
  if (!env || !env.PUSH_SUBS) return null;
  try { return await env.PUSH_SUBS.get('scj:' + String(nq).slice(0, 100), 'json'); } catch { return null; }
}
async function jumiaPut(env, nq, results, meta) {
  if (!env || !env.PUSH_SUBS) return;
  if (kvQuiet()) return;
  try {
    const row = { at: new Date().toISOString(), results: results || [] };
    if (meta) {
      /* Cards Jumia showed, how many carried a tracked link, and how many did
         not. The ratio decides how much of the Jumia side is actually ours. */
      row.cards = meta.cards || 0;
      row.tracked = meta.tracked || 0;
      row.untracked = meta.untracked || 0;
    }
    await env.PUSH_SUBS.put('scj:' + String(nq).slice(0, 100), JSON.stringify(row), { expirationTtl: JUMIA_STORE_TTL });
  } catch { /* a cache write must never break a search */ }
}
/* JUMIA WARM PASS (2026-12-19): the worker can reach Jumia directly, so the
   cron fills the Jumia side itself and the browser runner keeps its scarce
   slots for Noon. Top two tiers only, Jumia side only - this pass never reads
   or writes a noonwarm: entry. Six keys a tick is about 0.6 requests a
   minute and 864 a day: enough to refresh the keys people actually search
   inside two hours, polite enough not to get us thrown off the one retailer
   that still answers us. If Jumia challenges, the pass stops and backs off
   rather than retrying harder. */
const JUMIA_TIERS = 40;           // the hot tier only
const JUMIA_PASS_LIMIT = 2;

/* Warming is off until the KV write allowance resets (00:00 UTC on 2026-12-20).
   The cron is hourly from that deploy, so the resumed rate is about 24 ticks a
   day instead of 144. */
const WARM_RESUME_AT = Date.parse('2026-12-20T00:00:00Z');
/* ONE GATE FOR EVERY CACHE, ANALYTICS AND QUERY-COUNTER WRITE (2026-12-19
   22:45 EET). The namespace allows 1,000 writes a UTC day and the day stood at
   941 with over three hours left, so the remainder is reserved for the writes a
   visitor would notice if they failed: push signup, partner codes, rate
   limits. A cold search still answers from the live fetch - it just does not
   store what it found. Warming itself is paused by the cron's own
   WARM_RESUME_AT check; this gate catches the external writer and the
   per-visitor paths that the cron gate never touched. */
function kvQuiet() { return Date.now() < WARM_RESUME_AT; }
const JUMIA_CHALLENGE_BACKOFF_MS = 2 * 3600 * 1000;

async function jumiaStats(env) {
  return (await sGet('jstats')) || { runs: 0, fetches: 0, cards: 0, tracked: 0, untracked: 0 };
}

async function jumiaWarmPass(env, limit) {
  const max = Math.max(1, Math.min(limit || JUMIA_PASS_LIMIT, 12));
  let state = {};
  state = (await sGet('jstate')) || {};
  const now = Date.now();
  if (state.next && state.next > now) return { skipped: 'backoff', next_at: new Date(state.next).toISOString(), last_status: state.last_status || null };
  const idx = await warmIndex(env);
  const top = (idx.keys || []).slice(0, JUMIA_TIERS);
  let pos = 0;
  pos = (await sGet('jcursor')) || 0;
  const deepMap = await getJumiaDeep();
  const tried = [];
  let cards = 0, tracked = 0, untracked = 0, stored = 0, challenged = false, lastStatus = null;
  /* Pick the due keys first, then fetch three at a time: six sequential
     fetches at ~3s each would eat most of the cron's 30 second wall clock. */
  const due = [];
  for (let i = 0; i < top.length && due.length < max; i++) {
    const row = top[(pos + i) % top.length];
    const nq = normArW(row.q);
    const cur = await jumiaCached(env, nq);
    const age = cur && cur.at ? now - Date.parse(cur.at) : Infinity;
    if (age < JUMIA_FRESH_MS) continue;
    due.push({ q: row.q, nq });
  }
  for (let b = 0; b < due.length && !challenged; b += 3) {
    const slice = due.slice(b, b + 3);
    const got = await Promise.all(slice.map(async (item) => {
      tried.push(item.q);
      try { return { item, r: await searchJumia(item.q, true, deepMap) }; } catch { return { item, r: null }; }
    }));
    for (const pair of got) {
      const item = pair.item, r = pair.r;
      if (!r) continue;
      lastStatus = r.status || 0;
      const d = r.diag || {};
      if (r.status === 403 || r.status === 429 || r.status === 503 || d.challenge) { challenged = true; break; }
      if (!r.ok) continue;
      const trackedRows = trackedOnlyResults(r.results);
      const parsed = d.parsed || 0;
      cards += parsed;
      tracked += trackedRows.length;
      untracked += Math.max(0, parsed - trackedRows.length);
      await jumiaPut(env, item.nq, trackedRows, { cards: parsed, tracked: trackedRows.length, untracked: Math.max(0, parsed - trackedRows.length) });
      stored++;
    }
  }
  const nextPos = (pos + Math.max(tried.length, 1)) % Math.max(top.length, 1);
  const run = { at: new Date().toISOString(), tried, stored, cards, tracked, untracked, challenged, last_status: lastStatus, cursor: nextPos };
  const stats = await jumiaStats(env);
  stats.runs = (stats.runs || 0) + 1;
  stats.fetches = (stats.fetches || 0) + tried.length;
  stats.cards = (stats.cards || 0) + cards;
  stats.tracked = (stats.tracked || 0) + tracked;
  stats.untracked = (stats.untracked || 0) + untracked;
  stats.last_at = run.at;
  try {
    await sPut('jcursor', nextPos);
    await sPut('jrun', run, 7 * 24 * 3600);
    await sPut('jstats', stats);
    const nextState = challenged
      ? { fails: (state.fails || 0) + 1, next: Date.now() + JUMIA_CHALLENGE_BACKOFF_MS, last_status: lastStatus }
      : { fails: 0, next: 0, last_status: lastStatus };
    await sPut('jstate', nextState);
  } catch { /* best effort */ }
  return run;
}
async function jumiaRefresh(env, nq, q, deepMap) {
  try {
    const r = await searchJumia(q, false, deepMap);
    const t = trackedOnlyResults(r.results);
    if (t.length) await jumiaPut(env, nq, t);
  } catch { /* background refresh is best effort */ }
}
/* How old a warm entry may be before a search should go and ask Noon again.
   The tier the key sits in decides it: hot keys are meant to be fresh every
   few hours, the seeded tail once every two days. Unknown keys fall back to
   the old 4h rule. */
async function tierWindowFor(env, nq) {
  try {
    const idx = await env.PUSH_SUBS.get('wr:index', 'json');
    const rows = (idx && idx.keys) || [];
    for (const row of rows) {
      if (normArW(row.q) !== nq) continue;
      const tier = WARM_TIERS.find((t) => t.id === row.tier);
      return tier ? tier.everyMs : 4 * 3600 * 1000;
    }
  } catch { /* fall through */ }
  return 4 * 3600 * 1000;
}
async function warmEntry(env, q) {
  try {
    const e = await noonWarmGet(env, q);
    return e && e.at ? e : null;
  } catch { return null; }
}
async function warmState(env, q) {
  return (await sGet('st:' + q.slice(0, 100))) || {};
}
/* One small KV key holds {q: {at, n}} for every key that currently has
   results. Status and the key list are then two reads instead of a thousand:
   reading every noonwarm: entry per request took 16-66s once the universe
   reached 500 keys, which is warming time thrown away. The map is an
   accelerator, never the source of truth: a missing entry only makes a key
   look cold until its next save. */
async function seenMap(env) {
  return (await sGet('seen')) || {};
}
/* KV is the source of truth for what is warm: every noonwarm: entry carries
   its own timestamp. The seen map is only an accelerator, and it lives in the
   Cache API, which is per-location and empty after a deploy or on a location
   that has never served this traffic. So an empty map is rebuilt from the
   rows themselves rather than reported as "nothing is warm", and a status
   that cannot verify says so instead of printing 0%. */
async function seenVerified(env, keys, opts) {
  const map = await sGet('seen');
  if (map && Object.keys(map).length) {
    /* Never report a key cold on the map's word alone. The map is written by
       whichever location saved last, and the key index is rebuilt hourly, so a
       row saved after the last index cycle (or in another location) is missing
       here while its noonwarm: entry is sitting in KV. Coverage read 41 of 43
       on 2026-12-19 when both "empty" keys were warm, which is the kind of
       number someone repeats to a person. Read the row for the keys the map
       marks missing, capped so a status call stays a handful of reads. */
    const limit = (opts && opts.verify) || 40;
    const cold = (keys || []).filter((r) => !map[r.q] || !map[r.q].at).slice(0, limit);
    if (!cold.length) return { map, source: 'cache', uncertain: false };
    const merged = Object.assign({}, map);
    let found = 0;
    for (let i = 0; i < cold.length; i += 12) {
      const slice = cold.slice(i, i + 12);
      const got = await Promise.all(slice.map(async (row) => ({ q: row.q, e: await warmEntry(env, row.q).catch(() => null) })));
      for (const pair of got) if (pair.e && pair.e.at && !merged[pair.q]) { merged[pair.q] = { at: pair.e.at, n: (pair.e.results || []).length }; found++; }
    }
    return { map: merged, source: found ? 'cache+rows' : 'cache', uncertain: false };
  }
  const list = (keys || []).slice(0, 250);
  const fresh = {};
  for (let i = 0; i < list.length; i += 12) {
    const slice = list.slice(i, i + 12);
    const got = await Promise.all(slice.map(async (row) => ({ q: row.q, e: await warmEntry(env, row.q).catch(() => null) })));
    for (const pair of got) if (pair.e && pair.e.at) fresh[pair.q] = { at: pair.e.at, n: (pair.e.results || []).length };
  }
  const n = Object.keys(fresh).length;
  if (n) {
    await sPut('seen', fresh, 7 * 24 * 3600);
    return { map: fresh, source: 'kv-rebuild', uncertain: false };
  }
  return { map: {}, source: 'kv-empty', uncertain: true };
}
async function seenPut(env, q, at, count) {
  try {
    const m = await seenMap(env);
    m[q] = { at, n: count || 0 };
    await sPut('seen', m);
  } catch { /* best effort */ }
}
async function seenDel(env, q) {
  try {
    const m = await seenMap(env);
    if (m[q]) { delete m[q]; await sPut('seen', m); }
  } catch { /* best effort */ }
}
/* One cron tick: walk a few keys from the rotating cursor, refresh the ones
   whose tier says they are due, and back off exponentially when Noon refuses
   instead of leaving the key empty forever. */
async function warmBatch(env, limit) {
  if (kvQuiet()) return 0;
  const idx = await warmIndex(env);
  const max = limit || 6;
  let pos = 0;
  pos = (await sGet('cursor')) || 0;
  const tried = [];
  let ok = 0;
  for (let i = 0; i < idx.keys.length && tried.length < max; i++) {
    const row = idx.keys[(pos + i) % idx.keys.length];
    const tier = WARM_TIERS.find((t) => t.id === row.tier) || WARM_TIERS[WARM_TIERS.length - 1];
    const st = await warmState(env, row.q);
    const now = Date.now();
    if (st.next && st.next > now) continue;           // backing off after a refusal
    const ent = await warmEntry(env, row.q);
    const at = ent ? Date.parse(ent.at) : 0;
    if (now - at < tier.everyMs) continue;            // still fresh for its tier
    tried.push(row.q);
    let good = false;
    try {
      const r = await searchNoon(row.q, false);
      const tracked = trackedOnlyResults(r.results);
      if (r.ok && tracked.length) {
        await env.PUSH_SUBS.put('noonwarm:' + normArW(row.q).slice(0, 100), JSON.stringify({ at: new Date().toISOString(), query: row.q, results: tracked }));
        await sPut('st:' + row.q.slice(0, 100), { fails: 0, next: 0, ok: Date.now() });
        await seenPut(env, row.q, new Date().toISOString(), tracked.length);
        good = true;
        ok++;
      }
    } catch { /* a failed attempt is recorded below, never thrown */ }
    if (!good) {
      const fails = (st.fails || 0) + 1;
      const wait = Math.min(10 * 60 * 1000 * Math.pow(2, fails - 1), 6 * 3600 * 1000);
      await sPut('st:' + row.q.slice(0, 100), { fails, next: Date.now() + wait, ok: st.ok || 0 });
    }
  }
  const nextPos = (pos + Math.max(tried.length, 1)) % Math.max(idx.keys.length, 1);
  const run = { at: new Date().toISOString(), cursor: nextPos, tried, ok, failed: tried.length - ok };
  try {
    await sPut('cursor', nextPos);
    await sPut('run', run, 7 * 24 * 3600);
  } catch { /* summary is best effort */ }
  return run;
}
/* Housekeeping: a warm key whose query starts with "__" is a probe or a test
   row that no shopper can reach by a real search. Drop it rather than let it
   sit for the 30-day TTL. Runs on every cron tick; costs one list call. */
async function purgeGuardKeys(env) {
  let removed = [];
  try {
    const listed = await env.PUSH_SUBS.list({ prefix: 'noonwarm:__', limit: 20 });
    for (const k of listed.keys) {
      await env.PUSH_SUBS.delete(k.name);
      removed.push(k.name.slice('noonwarm:'.length));
    }
  } catch { /* housekeeping must never break a tick */ }
  return removed;
}
/* Coverage: of the keys we want warm, how many actually hold a recent answer. */
async function warmStatus(env) {
  const idx = await warmIndex(env);
  const ver = await seenVerified(env, idx.keys);
  const seen = ver.map;
  const now = Date.now();
  let f1 = 0, f6 = 0, f24 = 0, empty = 0;
  let searched = 0, searchedWarm = 0;
  for (const row of idx.keys) {
    const e = seen[row.q];
    if (!e || !e.at) { empty++; if (row.n) searched++; continue; }
    const age = now - Date.parse(e.at);
    if (age < 3600 * 1000) f1++;
    if (age < 6 * 3600 * 1000) f6++;
    if (age < 24 * 3600 * 1000) f24++;
    if (row.n) { searched++; searchedWarm++; }
  }
  const last = await sGet('run');
  return {
    keys: idx.keys.length,
    warm: idx.keys.length - empty,
    fresh_1h: f1,
    fresh_6h: f6,
    fresh_24h: f24,
    empty,
    coverage_pct: idx.keys.length ? Math.round(((idx.keys.length - empty) / idx.keys.length) * 1000) / 10 : 0,
    /* The number that matters: terms shoppers actually typed, and how many of
       them had a cached answer ready. */
    searched_keys: searched,
    searched_warm: searchedWarm,
    searched_pct: searched ? Math.round((searchedWarm / searched) * 1000) / 10 : null,
    index_at: idx.at,
    /* Where the freshness picture came from, and whether it could be
       verified at all. 0% with uncertain true means "we could not check",
       never "the cache is empty". */
    freshness_source: ver.source,
    uncertain: !!ver.uncertain,
    last_run: last || null,
  };
}
// ===== END WARM CACHE CONTROL PLANE =====

/* ===== D1 store: prices, alert subscriptions, search map (2026-12-20) =====
   The 2026-12-19 usage email was about KV key writes: 997 of the free plan's
   1,000 a day. The write-heavy classes are the Noon/Jumia price caches
   (noonwarm:, scj:), the alert subscriptions (sub:) and the bounded search
   map (sc:map, up to 288 writes a day by itself). They now live in D1, whose
   free plan allows 100,000 row writes and 5 million row reads a day.

   Everything else in this namespace is untouched and still runs on KV: rate
   limits, partner auth and reset codes, admin logs, the query counter and the
   first-party source counter. Their KV rows for the moved keys are left in
   place, never deleted, so a rollback needs no data restore.

   Modes live in D1 table d1mode (one row, changed with one SQL statement):
     shadow - read KV, write both, compare, serve KV  (migration + proof)
     d1     - read/write D1, fall back to KV on a miss (rollback stays open)
   The mode is cached in the isolate for 30 seconds. */
const D1_PREFIXES = ['sub:', 'noonwarm:', 'scj:'];
const D1_EXACT = { 'sc:map': 1 };
const D1_MODE_TTL_MS = 30000;
let D1_MODE = { mode: 'shadow', at: 0 };
let D1_MISS_AT = 0;

function d1Owns(key) {
  if (typeof key !== 'string') return false;
  if (D1_EXACT[key]) return true;
  for (let i = 0; i < D1_PREFIXES.length; i++) {
    const p = D1_PREFIXES[i];
    if (key.slice(0, p.length) === p) return true;
  }
  return false;
}

async function d1ModeOf(db) {
  if (!db) return 'kv';
  if (D1_MODE.at && Date.now() - D1_MODE.at < D1_MODE_TTL_MS) return D1_MODE.mode;
  try {
    const row = await db.prepare('SELECT mode FROM d1mode WHERE id = 1').first();
    D1_MODE = { mode: (row && row.mode) || 'shadow', at: Date.now() };
  } catch (e) {
    D1_MODE = { mode: D1_MODE.mode || 'shadow', at: Date.now() };
  }
  return D1_MODE.mode;
}

function d1Like(prefix) {
  return String(prefix).replace(/[\\%_]/g, (c) => '\\' + c) + '%';
}

function d1Store(kv, db) {
  async function rowGet(key) {
    const r = await db.prepare('SELECT value, expires_at FROM kv_store WHERE key = ?1').bind(key).first();
    if (!r) return null;
    if (r.expires_at && Number(r.expires_at) <= Date.now()) return null;
    return r.value;
  }
  async function rowPut(key, value, opts) {
    const ttl = opts && opts.expirationTtl ? Number(opts.expirationTtl) : 0;
    const exp = ttl > 0 ? Date.now() + ttl * 1000 : null;
    await db.prepare(
      'INSERT INTO kv_store (key, value, expires_at, updated_at) VALUES (?1, ?2, ?3, ?4) ' +
      'ON CONFLICT(key) DO UPDATE SET value = excluded.value, expires_at = excluded.expires_at, updated_at = excluded.updated_at'
    ).bind(key, String(value), exp, Date.now()).run();
  }
  function cast(v, type) {
    if (v === null || v === undefined) return null;
    if (type === 'json') { try { return JSON.parse(v); } catch (e) { return null; } }
    return v;
  }
  async function miss(key) {
    if (Date.now() - D1_MISS_AT < 300000) return;
    D1_MISS_AT = Date.now();
    try {
      await db.prepare('UPDATE d1stats SET mismatches = mismatches + 1, last_mismatch = ?1, updated_at = ?2 WHERE id = 1')
        .bind(String(key).slice(0, 90), new Date().toISOString()).run();
    } catch (e) { /* proof bookkeeping must never break a read */ }
  }
  return {
    async get(key, type) {
      if (!d1Owns(key)) return kv.get(key, type);
      const mode = await d1ModeOf(db);
      if (mode !== 'd1') {
        const kvRaw = await kv.get(key);
        try {
          const d1Raw = await rowGet(key);
          if (kvRaw !== null && d1Raw !== null && kvRaw !== d1Raw) await miss(key);
        } catch (e) { await miss(key); }
        return cast(kvRaw, type);
      }
      let raw = null;
      try { raw = await rowGet(key); } catch (e) { raw = null; }
      if (raw === null) {
        raw = await kv.get(key);
        if (raw !== null) await miss(key);
      } else if (key.slice(0, 9) === 'noonwarm:') {
        /* The external Noon warmer seeds KV directly (it cannot use
           /warmer/save), so a fresh KV seed must not be shadowed by the
           older D1 copy: serve whichever copy is newer. */
        try {
          const kvRaw = await kv.get(key);
          if (kvRaw !== null && kvRaw !== raw) {
            const atOf = (s) => { try { return Date.parse(JSON.parse(s).at) || 0; } catch (e) { return 0; } };
            if (atOf(kvRaw) > atOf(raw)) raw = kvRaw;
          }
        } catch (e) { /* D1 copy still served */ }
      }
      return cast(raw, type);
    },
    async put(key, value, opts) {
      if (!d1Owns(key)) return kv.put(key, value, opts);
      const mode = await d1ModeOf(db);
      if (mode !== 'd1') {
        await kv.put(key, value, opts);
        try { await rowPut(key, value, opts); } catch (e) { /* shadow write is proof only */ }
        return;
      }
      await rowPut(key, value, opts);
    },
    async delete(key) {
      if (!d1Owns(key)) return kv.delete(key);
      const mode = await d1ModeOf(db);
      if (mode !== 'd1') { try { await kv.delete(key); } catch (e) { /* snapshot */ } }
      try { await db.prepare('DELETE FROM kv_store WHERE key = ?1').bind(key).run(); } catch (e) { /* ignore */ }
    },
    async list(opts) {
      const o = opts || {};
      const prefix = o.prefix || '';
      const limit = Math.max(1, Math.min(Number(o.limit) || 1000, 1000));
      if (!prefix || !d1Owns(prefix)) return kv.list(opts);
      const mode = await d1ModeOf(db);
      if (mode !== 'd1') return kv.list(opts);
      const rows = await db.prepare(
        "SELECT key FROM kv_store WHERE key LIKE ?1 ESCAPE '\\' AND (expires_at IS NULL OR expires_at > ?2) ORDER BY key LIMIT ?3"
      ).bind(d1Like(prefix), Date.now(), limit).all();
      const keys = ((rows && rows.results) || []).map((r) => ({ name: r.key }));
      return { keys: keys, list_complete: true };
    },
  };
}

function withD1Store(env) {
  if (!env || !env.DB || !env.PUSH_SUBS) return env;
  if (env.__d1wrapped) return env;
  let store = null;
  return new Proxy(env, {
    get(target, prop) {
      if (prop === '__d1wrapped') return true;
      if (prop === 'PUSH_SUBS') {
        if (!store) store = d1Store(target.PUSH_SUBS, target.DB);
        return store;
      }
      const v = target[prop];
      return typeof v === 'function' ? v.bind(target) : v;
    },
  });
}

// ===== Reference prices (owner order 2026-12-30) =====
// GET /ref-prices?id=<catalog product id>
// Reference-only comparison against Egyptian stores (Raya, Elaraby,
// ElGhazawy, Salem, Amazon.eg, Noon). Prices are information only: this
// endpoint returns NO store URLs and the page renders no buy buttons for
// these sources, so no commission can leak. Salem is reference-only too.
// Strict rules: catalog id only (never a free URL or free search), fixed
// store allowlist, exact model token with full boundaries, installment
// figures never win, unknown stock never wins, blocked/failed sources are
// reported as «ما اتفحصتش» with the reason — no block bypassing, honest
// bot UA. Wording is «أقل سعر بين المصادر اللي اتفحصت», never a promise
// of the lowest price in Egypt. Amazon price display was explicitly
// approved by the owner on 2026-12-30 after a plain warning about
// Amazon's written prohibition; it still only appears if Amazon answers
// our honest server request, otherwise it shows as not checked.
const REF_BOT_UA = 'IshtryemtaBot/1.0 (+https://ishtryemta.com/)';
const REF_CACHE_TTL = 1800; // 30 minutes, checked_at always shown
const REF_STORES = [
  { id: 'raya', label: 'راية', hosts: ['www.rayashop.com', 'rayashop.com'],
    search: (m) => 'https://www.rayashop.com/en/search/' + encodeURIComponent(m) + '?search=' + encodeURIComponent(m),
    linkOk: (u) => /^\/en\/[a-z0-9-]{20,}$/i.test(u.pathname), maxPages: 3 },
  { id: 'elaraby', label: 'العربي', hosts: ['www.elarabygroup.com', 'elarabygroup.com'],
    search: (m) => 'https://www.elarabygroup.com/ar/catalogsearch/result/?q=' + encodeURIComponent(m),
    linkOk: (u) => /\.html$/i.test(u.pathname), maxPages: 1 },
  { id: 'ghazawy', label: 'الغزاوي', hosts: ['elghazawy.com', 'www.elghazawy.com'],
    search: (m) => 'https://elghazawy.com/ar/search?search=' + encodeURIComponent(m),
    linkOk: (u) => /^\/ar\/product\//i.test(u.pathname), maxPages: 1 },
  { id: 'salem', label: 'سالم اليكتريك', hosts: ['salem-store.com', 'www.salem-store.com'],
    search: (m) => 'https://salem-store.com/products?q=' + encodeURIComponent(m),
    linkOk: (m2) => /^\/product\//i.test(m2.pathname), maxPages: 1 },
  { id: 'amazon', label: 'أمازون مصر', hosts: ['www.amazon.eg', 'amazon.eg'],
    search: (m) => 'https://www.amazon.eg/s?k=' + encodeURIComponent(m),
    linkOk: (u) => /\/dp\//i.test(u.pathname), maxPages: 1 },
  { id: 'noon', label: 'نون', hosts: ['www.noon.com', 'noon.com'],
    search: (m) => 'https://www.noon.com/egypt-en/search/?q=' + encodeURIComponent(m),
    linkOk: (u) => /\/p\//i.test(u.pathname), maxPages: 1 },
];
const REF_ALL_HOSTS = new Set(REF_STORES.flatMap((s) => s.hosts));

function refEscapeRe(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
function refModelRe(model) {
  return new RegExp('(?<![A-Za-z0-9])' + refEscapeRe(model) + '(?![A-Za-z0-9])', 'i');
}
function refExtractModel(name) {
  const toks = String(name || '').match(/[A-Za-z0-9][A-Za-z0-9-]{4,}/g) || [];
  const cands = toks.filter((t) => /[A-Za-z]/.test(t) && /\d/.test(t));
  if (!cands.length) return null;
  cands.sort((a, b) => b.length - a.length);
  return cands[0].toUpperCase();
}
async function refFetch(url, allowedHosts, ms = 9000, maxBytes = 1500000) {
  let u;
  try { u = new URL(url); } catch (e) { return { ok: false, status: 0, reason: 'رابط غير صالح' }; }
  if (u.protocol !== 'https:' || !allowedHosts.includes(u.hostname)) {
    return { ok: false, status: 0, reason: 'مصدر غير مسموح' };
  }
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  try {
    const r = await fetch(u.toString(), {
      headers: { 'User-Agent': REF_BOT_UA, 'Accept-Language': 'ar-EG,ar;q=0.9,en;q=0.8' },
      redirect: 'follow', signal: ctrl.signal,
    });
    clearTimeout(timer);
    const finalHost = new URL(r.url).hostname;
    if (!allowedHosts.includes(finalHost)) return { ok: false, status: r.status, reason: 'تحويل لمصدر غير مسموح' };
    if (!r.ok) return { ok: false, status: r.status, reason: 'المصدر رد ' + r.status + ' — محجوب على طلبات السيرفر' };
    const len = Number(r.headers.get('content-length') || 0);
    if (len > maxBytes * 2) return { ok: false, status: r.status, reason: 'صفحة أكبر من الحد المسموح' };
    const text = (await r.text()).slice(0, maxBytes);
    return { ok: true, status: r.status, text, finalUrl: r.url };
  } catch (e) {
    clearTimeout(timer);
    return { ok: false, status: 0, reason: 'المصدر ما ردش في الوقت المسموح' };
  }
}
function refStripHtml(html) {
  return String(html || '')
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ').replace(/&amp;/gi, '&')
    .replace(/\s+/g, ' ').trim();
}
function refCandidates(html, baseUrl, store, model) {
  const re = refModelRe(model);
  const out = [];
  const seen = new Set();
  const linkRe = /href="([^"]+)"/gi;
  let m;
  while ((m = linkRe.exec(html)) !== null && out.length < store.maxPages) {
    let u;
    try { u = new URL(m[1].replace(/&amp;/g, '&'), baseUrl); } catch (e) { continue; }
    if (!store.hosts.includes(u.hostname) || !store.linkOk(u)) continue;
    const hay = decodeURIComponent(u.pathname + u.search);
    if (!re.test(hay)) continue;
    const key = u.origin + u.pathname;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(u.toString());
  }
  return out;
}
const REF_INSTALLMENT_RE = /قسط|تقسيط|شهري|مقدم|installment|monthly|per month|\/month/i;
const REF_OUT_RE = /غير متوفر|نفدت الكمية|نفد|غير متاح|out of stock|sold out|unavailable/i;
const REF_IN_RE = /متوفر|الكمية المتاحة|in stock|low stock|add to cart|أضف لسلة|أضف إلى السلة|اضف الى السلة/i;
function refParseOffer(html, model, refPrice) {
  const text = refStripHtml(html);
  const modelRe = new RegExp(refModelRe(model).source, 'gi');
  const modelIdx = [];
  let mm;
  while ((mm = modelRe.exec(text)) !== null && modelIdx.length < 20) modelIdx.push(mm.index);
  if (!modelIdx.length) return { status: 'not_found', reason: 'الموديل مش موجود في صفحة المصدر' };
  const priceRe = /([\d][\d,]{2,}(?:\.\d+)?)\s*(EGP|جنيه|ج\.م)/gi;
  let pm;
  while ((pm = priceRe.exec(text)) !== null) {
    const price = Number(pm[1].replace(/,/g, ''));
    if (!price || price < 100) continue;
    // The cash price sits next to the product title (a model occurrence).
    const near = modelIdx.some((i) => pm.index > i && pm.index - i < 700);
    if (!near) continue;
    const ctx = text.slice(Math.max(0, pm.index - 140), pm.index + 160);
    if (REF_INSTALLMENT_RE.test(ctx)) {
      return { status: 'excluded', reason: 'السعر الظاهر تقسيط — ما بيكسبش' };
    }
    if (refPrice && (price < refPrice * 0.35 || price > refPrice * 3)) {
      return { status: 'excluded', reason: 'سعر غير منطقي مقارنة بسعر الكتالوج — ما اتحسبش' };
    }
    const win = text.slice(Math.max(0, pm.index - 900), pm.index + 900);
    const qty = win.match(/الكمية المتاحة[:\s]*(\d+)/);
    let stock = 'unknown';
    if (qty) stock = Number(qty[1]) > 0 ? 'in' : 'out';
    else if (REF_OUT_RE.test(win)) stock = 'out';
    else if (REF_IN_RE.test(win)) stock = 'in';
    return { status: 'checked', price, currency: 'EGP', stock };
  }
  return { status: 'not_checked', reason: 'ما لقيناش سعر نقدي ظاهر جنب الموديل' };
}
async function refCheckStore(store, model, refPrice) {
  const base = { store: store.id, label: store.label, checked_at: new Date().toISOString() };
  const search = await refFetch(store.search(model), store.hosts);
  if (!search.ok) return { ...base, status: 'not_checked', reason: search.reason };
  const links = refCandidates(search.text, search.finalUrl, store, model);
  if (!links.length) return { ...base, status: 'not_found', reason: 'الموديل مش موجود عند المصدر' };
  let best = null;
  let last = null;
  for (const link of links) {
    const page = await refFetch(link, store.hosts);
    if (!page.ok) { last = { ...base, status: 'not_checked', reason: page.reason }; continue; }
    const offer = refParseOffer(page.text, model, refPrice);
    last = { ...base, ...offer };
    if (offer.status === 'checked' && offer.stock === 'in') {
      if (!best || offer.price < best.price) best = last;
    } else if (offer.status === 'checked' && !best) {
      best = last;
    }
  }
  return best || last || { ...base, status: 'not_checked', reason: 'ما اتفحصتش' };
}
async function refCatalogIndex(env) {
  const KEY = 'ref:catalog:v1';
  if (env.PUSH_SUBS) {
    try {
      const cached = await env.PUSH_SUBS.get(KEY, 'json');
      if (cached && Date.now() - cached.at < 6 * 3600 * 1000) return cached.items;
    } catch (e) { /* fall through to rebuild */ }
  }
  const r = await refFetch('https://ishtryemta.com/products.json', ['ishtryemta.com'], 15000, 4000000);
  if (!r.ok) return null;
  let data;
  try { data = JSON.parse(r.text); } catch (e) { return null; }
  const items = {};
  for (const p of data.products || []) {
    const prices = (p.retailers || []).map((x) => Number(x.price)).filter((x) => x > 0);
    items[p.id] = {
      name: p.name,
      model: refExtractModel(p.name),
      ref: prices.length ? Math.min(...prices) : null,
    };
  }
  if (env.PUSH_SUBS) {
    try { await env.PUSH_SUBS.put(KEY, JSON.stringify({ at: Date.now(), items })); } catch (e) { /* cache only */ }
  }
  return items;
}
async function handleRefPrices(request, env, ctx, u) {
  const origin = request.headers.get('Origin') || '';
  const referer = request.headers.get('Referer') || '';
  const fromSite = /^https:\/\/(www\.)?ishtryemta\.com$/i.test(origin)
    || /^https:\/\/(www\.)?ishtryemta\.com\//i.test(referer);
  if (!fromSite) return json({ error: 'forbidden' }, 403);
  if (!env.PUSH_SUBS) return json({ error: 'PUSH_SUBS KV not bound' }, 500);
  const id = (u.searchParams.get('id') || '').slice(0, 120);
  if (!/^[a-z0-9][a-z0-9-]*$/i.test(id)) return json({ error: 'bad id' }, 400);
  // Per-IP rate limit: this endpoint fans out to six stores.
  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const hour = new Date().toISOString().slice(0, 13);
  const rlKey = 'ref:rl:' + hour + ':' + ip;
  let rl = 0;
  try { rl = Number(await env.PUSH_SUBS.get(rlKey)) || 0; } catch (e) { /* ignore */ }
  if (rl >= 30) return json({ error: 'rate limited' }, 429);
  ctx.waitUntil(env.PUSH_SUBS.put(rlKey, String(rl + 1), { expirationTtl: 3700 }).catch(() => {}));
  const cacheKey = 'ref:prices:v1:' + id;
  try {
    const cached = await env.PUSH_SUBS.get(cacheKey, 'json');
    if (cached && Date.now() - cached.at < REF_CACHE_TTL * 1000) {
      return json({ ...cached.payload, cached: true });
    }
  } catch (e) { /* fall through */ }
  const catalog = await refCatalogIndex(env);
  if (!catalog) return json({ error: 'catalog unavailable' }, 503);
  const product = catalog[id];
  if (!product) return json({ error: 'unknown product' }, 404);
  const checkedAt = new Date().toISOString();
  if (!product.model) {
    return json({
      id, name: product.name, model: null, checked_at: checkedAt,
      phrase: 'أقل سعر بين المصادر اللي اتفحصت', lowest: null,
      sources: REF_STORES.map((s) => ({
        store: s.id, label: s.label, status: 'not_checked', checked_at: checkedAt,
        reason: 'المنتج مالوش موديل صريح في الكتالوج — المطابقة الصارمة مش ممكنة',
      })),
    });
  }
  const sources = await Promise.all(
    REF_STORES.map((s) => refCheckStore(s, product.model, product.ref)
      .catch(() => ({ store: s.id, label: s.label, status: 'not_checked', checked_at: checkedAt, reason: 'خطأ أثناء الفحص' })))
  );
  const winners = sources.filter((s) => s.status === 'checked' && s.stock === 'in' && s.price > 0);
  winners.sort((a, b) => a.price - b.price);
  const payload = {
    id, name: product.name, model: product.model, checked_at: checkedAt,
    phrase: 'أقل سعر بين المصادر اللي اتفحصت',
    lowest: winners.length
      ? { store: winners[0].store, label: winners[0].label, price: winners[0].price, currency: 'EGP', checked_at: winners[0].checked_at }
      : null,
    sources,
  };
  ctx.waitUntil(env.PUSH_SUBS.put(cacheKey, JSON.stringify({ at: Date.now(), payload }),
    { expirationTtl: REF_CACHE_TTL + 600 }).catch(() => {}));
  return json(payload);
}
// ===== End reference prices =====

export default {
  /* Cron: keep the warm cache moving. Noon answers this worker with 520, so
     most ticks record a failure and back off; the day it answers, the batch
     lands in KV and the site serves it. See WARM CACHE CONTROL PLANE. */
  async scheduled(event, env, ctx) {
    env = withD1Store(env);
    try {
      await purgeGuardKeys(env);
      /* 2026-12-19: the KV daily write allowance reached 90 percent with five
         hours of the UTC day left, and warming was the cause - a warmBatch
         tick can write a dozen keys (six results, six backoff records, the
         cursor and the run summary), and at every ten minutes that is over a
         thousand a day by itself. Warming is paused until the allowance
         resets, then resumes on the hourly cron below. Nothing a visitor
         needs is paused: search still reads whatever is warm and falls
         through to a real search when it is not. */
      if (Date.now() < WARM_RESUME_AT) return;
      /* Jumia side of the top two tiers: the worker can reach Jumia, so the
         browser runner never spends a slot on it. Never touches Noon keys. */
      try { await jumiaWarmPass(env, JUMIA_PASS_LIMIT); } catch { /* its own failure must not stop Noon */ }
      await warmBatch(env, 6);
    } catch (e) { /* a cron tick must never throw */ }
  },

  async fetch(request, env, ctx) {
    env = withD1Store(env);
    const u = new URL(request.url);
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });

    if (u.pathname === '/ref-prices' && request.method === 'GET') {
      return handleRefPrices(request, env, ctx, u);
    }

    // ---- partner portal routes (see handlePartner) ----
    if (u.pathname.startsWith('/partner/')) {
      return handlePartner(request, env, ctx, u);
    }

    // ---- admin panel routes (see handleAdmin) ----
    if (u.pathname === '/admin' || u.pathname.startsWith('/admin/')) {
      if (u.pathname === '/admin') return Response.redirect('https://ishtryemta.com/admin/', 302);
      return handleAdmin(request, env, ctx, u);
    }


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
      const subsAuth = (request.headers.get('Authorization') || '').replace(/^Bearer\s+/i, '');
      if (!env.NOTIFY_TOKEN || subsAuth !== env.NOTIFY_TOKEN) return json({ error: 'unauthorized' }, 401);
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
      const items = (body && Array.isArray(body.items) && body.items.length)
        ? body.items.filter(i => i && i.productId && i.title)
        : (body && body.productId && body.title ? [body] : []);
      if (!items.length) return json({ error: 'missing productId/title' }, 400);
      if (!env.VAPID_PRIVATE_KEY) return json({ error: 'VAPID_PRIVATE_KEY secret not set' }, 500);
      if (!env.PUSH_SUBS) return json({ error: 'PUSH_SUBS KV not bound' }, 500);
      const listed = await env.PUSH_SUBS.list({ prefix: 'sub:', limit: 1000 });
      const payloadFor = (it) => ({
        title: it.title,
        body: it.body || '',
        url: it.url || ('https://ishtryemta.com/products/' + it.productId + '.html'),
        productId: it.productId,
      });
      let sent = 0, failed = 0, gone = 0, matched = 0;
      const jobs = [];
      for (const k of listed.keys) {
        const v = await env.PUSH_SUBS.get(k.name, 'json');
        if (!v) continue;
        const follows = [...(v.productIds || []), ...(v.interests || [])];
        for (const it of items) {
        if (!follows.includes(it.productId)) continue;
        matched++;
        jobs.push((async () => {
          try {
            const status = await sendWebPush(v, payloadFor(it), env);
            if (status === 201 || status === 200) { sent++; }
            else if (status === 404 || status === 410) { gone++; await env.PUSH_SUBS.delete(k.name); }
            else { failed++; }
          } catch (e) { failed++; }
        })());
        }
      }
      await Promise.all(jobs);
      /* fmt travels with every send result so a log line says which code path
         built the payload: a regression to the old scheme shows up here, not
         only as a phone that never buzzes. */
      return json({ ok: true, fmt: PUSH_FMT, matched, sent, failed, gone });
    }

    if (u.pathname === '/go') {
      const store = (u.searchParams.get('store') || '').toLowerCase();
      const target = u.searchParams.get('url') || '';
      if (!target) return json({ error: 'missing url' }, 400);
      let dest = target;
      // COMMISSION RULE: a Jumia redirect goes ONLY to a harvested jmia.io
      // deep link — never to the plain product URL (zero commission).
      if (store === 'jumia') {
        const deep = deepLinkFor(target, await getJumiaDeep());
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
      // NOON + JUMIA-TRACKED-ONLY (owner order 2026-12-13 18:48, amending
      // 18:35 noon-only): Noon results carry our full affiliate UTM; Jumia
      // results appear ONLY with a harvested jmia.io buyUrl; Amazon never
      // enters live search. Anything else is dropped before responding, so
      // a customer can never buy untracked.
      const trackedOnly = trackedOnlyResults;
      /* Cache and warm-cache keys are built from the NORMALISED query, so
         «ايفون» and «آيفون» share one entry instead of missing each other. */
      const qNorm = normArW(q).slice(0, 100);
      const qKey = 'sc:' + qNorm;
      // Fresh-cache fast path: a repeated query within 10 minutes is served
      // instantly from the Cache API (tracked results only — old cache entries are
      // filtered by trackedOnly and ignored when nothing tracked remains).
      // debug=1 always bypasses it so diagnostics show the real status.
      if (!dbg) {
        try {
          const cached = await scGet(env, qKey);
          const fresh = cached && cached.at && (Date.now() - Date.parse(cached.at) < 600000);
          const cachedResults = fresh ? trackedOnly(cached.results) : [];
          // A cached entry with no Noon (written while Noon 520'd) must not
          // hide warm-cache Noon cards: fall through to live + warm merge.
          if (cachedResults.length && cachedResults.some((r) => r.store === 'noon')) {
            return json({ query: q, at: new Date().toISOString(), results: cachedResults, cached: true, cached_at: cached.at, sources: { cache: { ok: true, count: cachedResults.length, status: 200, cached: true } } });
          }
        } catch { /* cache read must never break search */ }
      }
      /* CACHE FIRST (owner ask 2026-12-19): a shopper should not wait for a
         site that refuses this worker on every request. When a warm entry is
         inside its tier window, Noon is answered from the cache with no
         network call at all; Jumia is still fetched live because its tracked
         cards are real results. A missing or stale entry falls through to the
         live path below, which serves a stale copy only flagged as stale. */
      if (!dbg && env.PUSH_SUBS) {
        try {
          const cands = [];
          const rawCands = [];
          for (const c of [q].concat(queryVariants(q))) {
            const nq = normArW(c);
            if (nq && cands.indexOf(nq) < 0) { cands.push(nq); rawCands.push(c); }
          }
          const [entries, deepMap0] = await Promise.all([
            Promise.all(rawCands.map((c) => noonWarmGet(env, c).catch(() => null))),
            getJumiaDeep().catch(() => null),
          ]);
          let hit = null, hitKey = null;
          for (let i = 0; i < entries.length; i++) {
            const e = entries[i];
            if (e && e.at && (e.results || []).length) { hit = e; hitKey = cands[i]; break; }
          }
          if (hit) {
            const win = await tierWindowFor(env, hitKey);
            const age = Date.now() - Date.parse(hit.at);
            const cachedNoon = trackedOnly(hit.results);
            if (age < win && cachedNoon.length) {
              /* Jumia: serve its cached copy while a refresh runs behind
                 it, and never let a slow fetch hold the page. A copy past
                 its fresh window is served marked stale, never as current. */
              const nqJ = normArW(q);
              let jumiaFast = [];
              let jumiaMeta = { ok: false, count: 0, status: 0 };
              const jc = await jumiaCached(env, nqJ);
              if (jc && jc.at && (jc.results || []).length) {
                const ageJ = Date.now() - Date.parse(jc.at);
                jumiaFast = trackedOnly(jc.results);
                jumiaMeta = { ok: true, count: jumiaFast.length, status: 200, cached: true, stale: ageJ >= JUMIA_FRESH_MS, cached_at: jc.at };
                if (ageJ >= JUMIA_FRESH_MS && ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(jumiaRefresh(env, nqJ, q, deepMap0));
              } else {
                const jr = await withBudget(searchJumia(q, false, deepMap0).catch(() => null), JUMIA_BUDGET_MS);
                if (jr) {
                  jumiaFast = trackedOnly(jr.results);
                  jumiaMeta = { ok: jr.ok, count: jumiaFast.length, status: jr.status, error: jr.error || null };
                  if (jumiaFast.length && ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(jumiaPut(env, nqJ, jumiaFast));
                } else {
                  jumiaMeta = { ok: false, count: 0, status: 0, budget_ms: JUMIA_BUDGET_MS, note: 'jumia_budget_exceeded' };
                  if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(jumiaRefresh(env, nqJ, q, deepMap0));
                }
              }
              const results = [...cachedNoon, ...jumiaFast].sort((a, b) => a.price - b.price);
              return json({
                query: q,
                at: new Date().toISOString(),
                results,
                cached: true,
                stale: false,
                cached_at: hit.at,
                sources: {
                  query: { raw: q, normalised: qNorm, tried: [q], used: q },
                  noon: { ok: true, count: cachedNoon.length, status: 200, cached: true, stale: false, cache_first: true, cached_at: hit.at, warm_key: hitKey },
                  jumia: jumiaMeta,
                },
              });
            }
          }
        } catch { /* the fast path must never break search */ }
      }
      const deepMap = await getJumiaDeep();
      /* Try the query variants in order (raw, joined, English alias, Arabic
         alias) and stop as soon as both stores have answered. A single
         Arabic word that Noon does not index («ايفون», «لابتوب») now reaches
         the same products as its English spelling. */
      const variants = queryVariants(q);
      const tried = [];
      let n = { store: 'noon', ok: false, status: 0, results: [] };
      let j = { store: 'jumia', ok: false, status: 0, results: [] };
      for (const v of variants) {
        tried.push(v);
        const [nn, jj] = await Promise.all([
          searchNoon(v, dbg),
          withBudget(searchJumia(v, dbg, deepMap).catch(() => null), JUMIA_BUDGET_MS * 2),
        ]).then(([a, b]) => [a, b || { store: 'jumia', ok: false, status: 0, results: [], budget_ms: JUMIA_BUDGET_MS * 2 }]);
        if (!n.results.length) n = nn;
        if (!j.results.length) j = jj;
        if (n.results.length && j.results.length) break;
      }
      const queryUsed = tried.length ? tried[tried.length - 1] : q;
      let noonResults = trackedOnly(n.results);
      // NOON WARM CACHE (2026-12-13): Noon 520s every direct worker request
      // (WAF on Cloudflare Workers egress; worked until ~2026-12-06). A
      // scheduled warmer fetches real Noon results from an accepted
      // environment every 30 min into KV 'noonwarm:<query>'; when live
      // Noon returns nothing, serve that (max 4.5h old, flagged cached with
      // its fetch time) instead of zero Noon cards. Exact query first,
      // then the warmed query that contains every token the visitor typed.
      // Never the other direction: a broader entry is not an answer to a
      // narrower question (see the guard below).
      let noonCache = null;
      if (!noonResults.length && env.PUSH_SUBS) {
        try {
          /* The warmer stores Noon results under the queries it was given -
             English brands and Arabic category words. Look the raw query up
             first, then each alias variant, so «ايفون» reaches the «iphone»
             entry instead of coming back empty while Noon is 520. */
          const seenQ = [];
          for (const cand of [q].concat(variants)) {
            const nq = normArW(cand);
            if (!nq || seenQ.indexOf(nq) >= 0) continue;
            seenQ.push(nq);
            let entry = await noonWarmGet(env, cand);
            if (!entry || !entry.results || !entry.results.length) {
              const listed = await env.PUSH_SUBS.list({ prefix: 'noonwarm:', limit: 100 });
              const qTokens = new Set(nq.split(' '));
              let bestKey = null;
              let bestScore = 0;
              for (const k of listed.keys) {
                /* Normalise the stored key too: the warmer writes «ثلاجة»,
                   the shopper types «تلاجة», and the two must still meet. */
                const wq = normArW(k.name.slice('noonwarm:'.length));
                const wTokens = wq.split(' ');
                /* GUARD (2026-12-21): only a neighbour that contains every
                   token the visitor typed may stand in for the query. The old
                   subset direction mapped «honor 500» onto «honor» and served
                   other models as if they were the answer to the model the
                   shopper asked for. A narrower question with no entry of its
                   own now returns nothing from Noon, which is honest, instead
                   of the brand's other products. */
                const superset = [...qTokens].every((t) => wTokens.includes(t));
                const score = superset ? wTokens.length : 0;
                if (score > bestScore) { bestScore = score; bestKey = k.name; }
              }
              if (bestKey) entry = await env.PUSH_SUBS.get(bestKey, 'json');
            }
            const ageMs = entry && entry.at ? Date.now() - Date.parse(entry.at) : Infinity;
            if (entry && entry.results && ageMs < 4.5 * 3600000) {
              const cachedNoon = trackedOnly(entry.results);
              if (cachedNoon.length) {
                noonResults = cachedNoon;
                noonCache = { cached: true, cached_at: entry.at, query: entry.query || null, warm_key: nq };
                break;
              }
            }
          }
        } catch { /* warm-cache read must never break search */ }
      }
      /* LAST GOOD COPY (owner ask 2026-12-19): when Noon is down for days the
         4.5h freshness rule above leaves the card empty even though we hold a
         real answer. Serve the newest one we have, flagged stale, instead of
         showing nothing - the shopper sees the product, the card says how old
         the price is. */
      if (!noonResults.length && env.PUSH_SUBS) {
        try {
          let best = null;
          for (const cand of [q].concat(variants)) {
            const nq = normArW(cand);
            if (!nq) continue;
            const e = await noonWarmGet(env, cand);
            if (!e || !e.at || !e.results || !e.results.length) continue;
            if (!best || Date.parse(e.at) > Date.parse(best.at)) best = e;
          }
          if (best) {
            const cachedNoon = trackedOnly(best.results);
            if (cachedNoon.length) {
              noonResults = cachedNoon;
              noonCache = { cached: true, stale: true, cached_at: best.at, query: best.query || null };
            }
          }
        } catch { /* last-good read must never break search */ }
      }
      const jumiaResults = trackedOnly(j.results);
      const results = [...noonResults, ...jumiaResults].sort((a, b) => a.price - b.price);
      const sources = {
        query: { raw: q, normalised: qNorm, tried: tried, used: queryUsed },
        noon: { ok: n.ok || !!noonCache, count: noonResults.length, status: n.status, error: n.error, attempts: n.attempts, attemptsLog: dbg ? n.attemptsLog : undefined, searchUrl: n.searchUrl, diag: n.diag, ...(noonCache || {}) },
        jumia: { ok: j.ok, count: jumiaResults.length, status: j.status, error: j.error, attempts: j.attempts, searchUrl: j.searchUrl, diag: j.diag },
      };
      // STALE CACHE FALLBACK: when both sources fail (e.g. Noon 520),
      // serve the last good tracked results for this exact query (at most
      // 1h old, flagged stale) instead of an empty search. Cache lives in the
      // Cache API (no daily write quota); writes throttled to one per query
      // per 50 min via ctx.waitUntil.
      if (results.length === 0 && !n.ok && !j.ok) {
        try {
          const cached = await scGet(env, qKey);
          const cachedResults = cached ? trackedOnly(cached.results) : [];
          if (cachedResults.length) {
            return json({ query: q, at: new Date().toISOString(), results: cachedResults, stale: true, cached_at: cached.at, sources: { ...sources, cache: { hit: true, cached_at: cached.at } } });
          }
        } catch { /* cache read must never break search */ }
      }
      if (results.length > 0 && ctx && typeof ctx.waitUntil === 'function') {
        const payload = { at: new Date().toISOString(), results };
        ctx.waitUntil(scMaybePut(ctx, env, qKey, payload));
      }
      return json({
        query: q,
        at: new Date().toISOString(),
        results,
        sources,
      });
    }

    if (u.pathname === '/v1/hit') {
      /* One hit per page view from the site's own script. Referral host and
         utm tags only - nothing that identifies a person. */
      if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });
      const org = request.headers.get('Origin') || '';
      if (org && !/^https?:\/\/(ishtryemta\.com|www\.ishtryemta\.com|ishtryemta\.pages\.dev|[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev)$/i.test(org)) {
        return new Response(null, { status: 204, headers: CORS });
      }
      let b = {};
      try { b = await request.json(); } catch (e) { b = {}; }
      const force = srcBuffer({
        h: srcClean(b.r, 80), s: srcClean(b.s, 40), m: srcClean(b.m, 40),
        c: srcClean(b.c, 60), ct: srcClean(b.ct, 40), p: srcPath(b.p),
      });
      ctx.waitUntil(srcFlush(env, force));
      return new Response(null, { status: 204, headers: CORS });
    }
    if (u.pathname === '/qlog') {
      /* Called by the site's search box (sendBeacon), never by a shopper's
         click. Only the query text is stored, as a counter. */
      const origin = request.headers.get('Origin') || request.headers.get('Referer') || '';
      if (origin && !/^https?:\/\/(ishtryemta\.com|www\.ishtryemta\.com|ishtryemta\.pages\.dev|[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev)/i.test(origin)) {
        return new Response(null, { status: 204, headers: CORS });
      }
      await qlog(env, u.searchParams.get('q') || '');
      return new Response(null, { status: 204, headers: CORS });
    }
    if (u.pathname === '/warmer/keys' && u.searchParams.get('rebuild') === '1') {
      /* One-off rebuild of the freshness map from the rows themselves, for
         when the map lives somewhere it can be lost (it moved to the Cache
         API on 2026-12-19). Costs one KV read per warm key and no writes. */
      const rOrigin = request.headers.get('Origin') || request.headers.get('Referer') || '';
      const rTok = u.searchParams.get('token') || '';
      const rSame = /^https?:\/\/(ishtryemta\.com|www\.ishtryemta\.com|ishtryemta\.pages\.dev|[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev)/i.test(rOrigin);
      if (!rSame && !(env.NOTIFY_TOKEN && rTok === env.NOTIFY_TOKEN)) return json({ error: 'forbidden' }, 403);
      const listed = await env.PUSH_SUBS.list({ prefix: 'noonwarm:', limit: 1000 });
      const map = {};
      for (const k of listed.keys) {
        const e = await env.PUSH_SUBS.get(k.name, 'json');
        if (e && e.at) map[k.name.slice('noonwarm:'.length)] = { at: e.at, n: (e.results || []).length };
      }
      if (u.searchParams.get('forget') === '1') { await sDel('seen'); return json({ forgot: true }); }
      if (u.searchParams.get('clear') === '1') await sDel('seen');
      await sPut('seen', map, 7 * 24 * 3600);
      return json({ rebuilt: Object.keys(map).length, cleared: u.searchParams.get('clear') === '1' });
    }
    if (u.pathname === '/warmer/keys') {
      const idx = await warmIndex(env, u.searchParams.get('refresh') === '1');
      const limit = Math.min(parseInt(u.searchParams.get('limit') || '300', 10) || 300, WARM_MAX);
      /* Served from the stored index and the seen map: two reads for the
         whole list. ?full=1 falls back to per-key reads for backoff detail,
         which is the slow path and should not be polled. */
      const full = u.searchParams.get('full') === '1';
      const verK = await seenVerified(env, idx.keys);
      const seen = verK.map;
      const out = [];
      for (const row of idx.keys.slice(0, limit)) {
        const tier = WARM_TIERS.find((t) => t.id === row.tier) || WARM_TIERS[WARM_TIERS.length - 1];
        const e = seen[row.q];
        const item = {
          q: row.q, tier: row.tier, every_s: Math.round(tier.everyMs / 1000),
          /* n is how often shoppers typed this on the site: the only honest
             way to answer "were the terms people actually searched served
             from the cache". 0 means the row is a seed or the curated list. */
          n: row.n || 0, seed: !!row.seed,
          last_ok: e ? e.at : null, results: e ? (e.n || 0) : 0,
        };
        if (full) {
          const st = await warmState(env, row.q);
          item.fails = st.fails || 0;
          item.next_at = st.next ? new Date(st.next).toISOString() : null;
        }
        out.push(item);
      }
      return json({ at: new Date().toISOString(), count: out.length, keys: out });
    }
    if (u.pathname === '/warmer/save' && request.method === 'POST') {
      /* WRITE PATH for a browser agent that can reach Noon (the worker cannot:
         520 on every path). Same shape the external writer leaves behind, so
         search reads it with no extra code: noonwarm:<q> = {at, query,
         results[]}, plus a cleared backoff counter for that key.
         Auth: Authorization: Bearer <WARMER_TOKEN> (Worker secret). */
      const auth = request.headers.get('Authorization') || '';
      const tok = auth.replace(/^Bearer\s+/i, '').trim() || (u.searchParams.get('token') || '');
      if (!env.WARMER_TOKEN || tok !== env.WARMER_TOKEN) return json({ error: 'unauthorized' }, 401);
      let body = null;
      try { body = await request.json(); } catch { return json({ error: 'bad_json' }, 400); }
      const q = normArW(body && (body.q || body.query) || '').slice(0, 100);
      if (!q) return json({ error: 'missing_q' }, 400);
      /* Write ceiling: refuse the save outright while the daily allowance is
         being protected, and say why, so the runner backs off instead of
         retrying. 503 is the shape it already handles for a full allowance. */
      if (kvQuiet()) {
        return json({ saved: false, q, error: 'kv_quiet', note: 'warming paused until the KV write allowance resets at 00:00 UTC' }, 503);
      }
      /* A runner may send a plain Noon product URL; derive the tracked link
         here, from the same suffix the catalogue uses, so the rule lives in
         one place. Rows with neither a product URL nor a tracked link are
         still dropped. */
      const rows = ((body && body.results) || []).map((r) => {
        const row = Object.assign({}, r);
        if (!row.buyUrl && row.url) {
          const t = trackedNoonUrl(row.url);
          if (t) row.buyUrl = t;
        }
        return row;
      });
      const tracked = trackedOnlyResults(rows);
      if (!tracked.length) return json({ error: 'no_tracked_results', note: 'every row needs a tracked buyUrl (Noon UTM or jmia.io)' }, 400);
      const at = new Date().toISOString();
      try {
        await env.PUSH_SUBS.put('noonwarm:' + normArW(q).slice(0, 100), JSON.stringify({ at, query: q, results: tracked }), { expirationTtl: 30 * 24 * 3600 });
      } catch (e) {
        /* The free plan's 1,000 writes a day can run out. Say so plainly so
           the runner backs off instead of hammering, and never pretend the
           row was stored. */
        return json({ saved: false, q, error: 'kv_write_failed', note: 'KV daily write limit reached or KV refused the write' }, 503);
      }
      await seenPut(env, q, at, tracked.length);
      return json({ saved: true, q, at, results: tracked.length });
    }
    if (u.pathname === '/warmer/seed' && (request.method === 'POST' || request.method === 'GET')) {
      /* Seeds come from GA4 / Search Console: what people already type to find
         the site. Guarded like /qlog (same-origin) so nobody else can shape
         what the store warms. */
      const origin = request.headers.get('Origin') || request.headers.get('Referer') || '';
      const tok = u.searchParams.get('token') || '';
      const sameOrigin = /^https?:\/\/(ishtryemta\.com|www\.ishtryemta\.com|ishtryemta\.pages\.dev|[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev)/i.test(origin);
      if (!sameOrigin && !(env.NOTIFY_TOKEN && tok === env.NOTIFY_TOKEN)) {
        return json({ error: 'forbidden' }, 403);
      }
      let list = [];
      if (request.method === 'POST') {
        try { const body = await request.json(); list = Array.isArray(body) ? body : (body.queries || []); } catch { list = []; }
      } else {
        list = (u.searchParams.get('q') || '').split('|');
      }
      list = list.map((x) => String(x || '').trim()).filter((x) => x.length >= 2 && x.length <= 60).slice(0, 600);
      const payload = { at: new Date().toISOString(), queries: list };
      await env.PUSH_SUBS.put('wr:seed', JSON.stringify(payload));
      await warmIndex(env, true);
      return json({ stored: list.length, at: payload.at });
    }
    if (u.pathname === '/warmer/purge' && request.method === 'POST') {
      /* Admin delete for one warm key: POST /warmer/purge?q=<query> */
      const auth = request.headers.get('Authorization') || '';
      const tok = auth.replace(/^Bearer\s+/i, '').trim();
      if (!env.WARMER_TOKEN || tok !== env.WARMER_TOKEN) return json({ error: 'unauthorized' }, 401);
      const q = normArW(u.searchParams.get('q') || '').slice(0, 100);
      if (!q) return json({ error: 'missing_q' }, 400);
      await env.PUSH_SUBS.delete('noonwarm:' + q);
      await sDel('st:' + q);
      await seenDel(env, q);
      return json({ purged: true, q });
    }
    if (u.pathname === '/warmer/jumia') {
      /* Read-only view of the Jumia warm pass. ?run=1 forces one pass, guarded
         like /warmer/seed so it cannot be used as a free proxy for strangers. */
      const wantRun = u.searchParams.get('run') === '1';
      if (wantRun) {
        const origin = request.headers.get('Origin') || request.headers.get('Referer') || '';
        const tok = u.searchParams.get('token') || '';
        const sameOrigin = /^https?:\/\/(ishtryemta\.com|www\.ishtryemta\.com|ishtryemta\.pages\.dev|[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev)/i.test(origin);
        if (!sameOrigin && !(env.NOTIFY_TOKEN && tok === env.NOTIFY_TOKEN)) return json({ error: 'forbidden' }, 403);
        if (kvQuiet()) return json({ skipped: 'kv_quiet', note: 'warming paused until the KV write allowance resets at 00:00 UTC' }, 503);
        try {
          return json({ run: await jumiaWarmPass(env, parseInt(u.searchParams.get('n') || '6', 10) || 6) });
        } catch (e) {
          return json({ error: 'pass_failed', detail: String((e && e.message) || e).slice(0, 200) }, 500);
        }
      }
      const [state, last, stats] = await Promise.all([
        sGet('jstate'),
        sGet('jrun'),
        jumiaStats(env),
      ]);
      return json({
        state: state || {},
        last: last || null,
        totals: stats,
        ratio: stats && stats.cards ? Math.round((stats.tracked / stats.cards) * 1000) / 10 : null,
        tiers: JUMIA_TIERS,
        per_tick: JUMIA_PASS_LIMIT,
      });
    }
    if (u.pathname === '/warmer/status') {
      return json(await warmStatus(env));
    }
    if (u.pathname === '/warmer/run') {
      return json(await warmBatch(env, Math.min(parseInt(u.searchParams.get('n') || '6', 10) || 6, 20)));
    }
    return json({ service: 'ishtryemta-live', ok: true, endpoints: ['/search?q=...', '/qlog?q=...', '/warmer/keys', '/warmer/status', '/resolve-link?url=...', '/go?store=jumia&url=...', 'POST /subscribe', 'POST /notify', 'GET /subs'] });
  },
};


