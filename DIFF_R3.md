# DIFF_R3 — فروق الجولة الثالثة + إعادة الأساس + حماية الموقع
# تاريخ: 2026-12-07 — الفرع: feature/demand-affiliate-intel
# ملاحظة منهجية: هذه الفروق مكتوبة يدويًا من القراءة الكاملة للملفات
# (الوكيل الفرعي بلا git وبلا تنفيذ أوامر). الـ `diff -u` الميكانيكي
# ضد الأصل الحي يبقى إلزاميًا وقت الاختبار (انظر VERIFICATION.md §4).

## 1 — الملفات المعدَّلة في R3 (4 ملفات + ملفات جديدة)
| الملف | طبيعة التغيير |
|---|---|
| `worker/ishtryemta-live.js` | §2 — تغييرات DI فقط |
| `top20.py` | §3 — إصلاح المنطقة الزمنية + kvOps |
| `stats.html` | §3 — سطر تكلفة kvOps |
| `shard-sim.js` | جديد — سكربت محاكاة قابل للتشغيل |
| `local-tests/` | جديد — محلي فقط (لا يُرفع — انظر §5) |
| `build.py` | بلا تغيير في R3 (إعادة أساس فقط — انظر §4) |
| `analytics.js` | بلا تغيير في R3 |

## 2 — فروق worker/ishtryemta-live.js (ضد نسخة الفرع R2)
### 2.1 سطر الترويسة
```diff
-// GET /stats?days=N -> aggregated demand stats for stats.html / top20.py — R2: Bearer STATS_TOKEN, Cairo days
+// GET /stats?days=N -> aggregated demand stats for stats.html / top20.py — R2: Bearer STATS_TOKEN, Cairo days — R3: bulk reads (~90 KV ops for 30 days)
```

### 2.2 تعليق R3 في ترويسة DI (يُضاف بعد تعليق R2، قبل سطر الحدود)
```diff
+// R3 (2026-12-07) — قراءة جماعية (bulk reads) في /stats: بدل get منفصل
+//     لكل مفتاح (حتى ~5,760 عملية في استدعاء واحد لنافذة 30 يومًا — فوق
+//     حد الـ 1,000 عملية/استدعاء)، تُقرأ المفاتيح بدفعات 100 عبر
+//     kv.get(array, 'json') — كل دفعة تُحتسب عملية واحدة. نافذة 30 يومًا
+//     كاملة تكلف ~90 عملية بدل ~5,800. لا cron ولا D1 ولا rollup ولا أي
+//     بنية جديدة — نفس الـ namespace ونفس المفاتيح ونفس التجميع.
+//     المصدر: developers.cloudflare.com/kv/api/read-key-value-pairs
+//     (محدَّثة 2026-12-01، جُلبت 2026-12-06): «get(keys) — Max: 100 keys»
+//     و«bulk read operations ... count as a single operation against the
+//     1,000 operation limit». كل مفتاح داخل الدفعة ما زال يُحسب قراءة
+//     ضمن حد الـ 100K قراءة/يوم — القراءات لا العمليات هي ما يُحسب هنا.
```

### 2.3 ثوابت جديدة
```diff
 const DI_OPS_FLUSH_MS = 10 * 60 * 1000; // حفظ عدّادات المراقبة كل 10 دقائق كحد أقصى
+const DI_BULK_GET_MAX_KEYS = 100; // حد Cloudflare للقراءة الجماعية: 100 مفتاح لكل get (أكثر من ذلك = 400)
+const DI_STATS_OPS_BUDGET = 950; // سقف دفاعي لعمليات KV في استدعاء /stats واحد (الحد الرسمي 1,000؛ هامش 50)
 // --- DEMAND INTEL END ---
```

### 2.4 دالة جديدة `diBulkGetDocs` (تُدرج قبل `diStats` مباشرة)
```diff
+/* قراءة جماعية (R3 — Cloudflare KV bulk reads، أبريل 2025):
+   kv.get(arrayOfKeys, 'json') يقرأ حتى 100 مفتاح في عملية KV واحدة
+   (المصدر الرسمي: kv/api/read-key-value-pairs، محدَّثة 2026-12-01:
+   «get(keys) — Max: 100 keys» و«bulk read operations ... count as a
+   single operation against the 1,000 operation limit»). تُرجع Map من
+   المفتاح إلى القيمة المحلَّلة (أو null للمفتاح الغائب). كل مفتاح داخل
+   الدفعة ما زال يُحسب قراءة ضمن حد الـ 100K قراءة/يوم — الدفعات
+   توفر عمليات الاستدعاء لا القراءات. تُجمع كل دفعة فور قراءتها
+   (ذاكرة قصوى = دفعة واحدة ≈ 100 مستند) بدل تجميع كل النافذة.
+   Miniflare يدعمها منذ 4.20250321.1 (PR #8623) — اختبار wrangler
+   المحلي يغطيها. تجاوز 100 مفتاح في دفعة واحدة يرد 400 من KV. */
+async function diBulkGetDocs(kv, keys) {
+  const out = new Map();
+  for (let i = 0; i < keys.length; i += DI_BULK_GET_MAX_KEYS) {
+    const chunk = keys.slice(i, i + DI_BULK_GET_MAX_KEYS);
+    const m = await kv.get(chunk, 'json');
+    if (m && typeof m.entries === 'function') {
+      for (const [k, v] of m.entries()) out.set(k, v);
+    } else if (m && typeof m === 'object') {
+      for (const k of chunk) out.set(k, m[k] == null ? null : m[k]);
+    } else {
+      throw new Error('bulk get returned unexpected type');
+    }
+  }
+  return out;
+}
+
 async function diStats(env, days) {
```

### 2.5 `diStats` — هيكل القراءة (التغيير الجوهري)
القديم (R2): داخل حلقة السرد لكل يوم، لكل مفتاح `const doc = await kv.get(k.name, 'json')`
ثم التجميع فورًا — حتى 5,760 get منفصل لنافذة 30 يومًا.
الجديد (R3): ثلاث مراحل، والتجميع نفسه بلا أي تغيير في المنطق:
```diff
   const keyRe = /^di:day:(\d{4}-\d{2}-\d{2}):(\d{2})(?::s\d+)?$/;
-  for (const d of [...utcDates].sort()) {
-    let cursor = undefined;
-    let pages = 0;
-    do {
-      const listed = await kv.list({ prefix: DI_PREFIX + d, limit: 1000, cursor });
-      listCalls++;
-      for (const k of listed.keys) {
-        const m = k.name.match(keyRe);
-        if (!m) continue;
-        const hourStart = new Date(m[1] + 'T' + m[2] + ':00:00.000Z');
-        const cairoDay = diCairoDate(hourStart);
-        if (!wantedCairo.has(cairoDay)) continue;
-        const doc = await kv.get(k.name, 'json');
-        if (!doc || typeof doc !== 'object') continue;
-        const day = perDay[cairoDay] || (perDay[cairoDay] = { date: cairoDay, searches: 0, clicks: 0, views: 0 });
-        let daySearches = 0, dayClicks = 0, dayViews = 0;
+  // المرحلة 1 (R3): جمع أسماء المفاتيح فقط من السرد (بلا قراءة قيم).
+  const names = [];
+  for (const d of [...utcDates].sort()) {
+    let cursor = undefined;
+    let pages = 0;
+    do {
+      const listed = await kv.list({ prefix: DI_PREFIX + d, limit: 1000, cursor });
+      listCalls++;
+      for (const k of listed.keys) {
+        const m = k.name.match(keyRe);
+        if (!m) continue;
+        const hourStart = new Date(m[1] + 'T' + m[2] + ':00:00.000Z');
+        const cairoDay = diCairoDate(hourStart);
+        if (!wantedCairo.has(cairoDay)) continue;
+        names.push({ name: k.name, cairoDay });
+      }
+      cursor = listed.list_complete ? undefined : listed.cursor;
+      pages++;
+    } while (cursor && pages < 2);
+  }
+  // السقف الدفاعي (R3): يُحسب قبل أي قراءة قيم.
+  const bulkCalls = Math.ceil(names.length / DI_BULK_GET_MAX_KEYS);
+  const kvOps = listCalls + bulkCalls + 1; // +1 = قراءة مستندات ops الجماعية في diReadOps
+  if (kvOps > DI_STATS_OPS_BUDGET) throw new Error('stats_too_large');
+  // المرحلة 2 (R3): قراءة جماعية بدفعات 100 وتجميع كل دفعة فورًا.
+  for (let i = 0; i < names.length; i += DI_BULK_GET_MAX_KEYS) {
+    const slice = names.slice(i, i + DI_BULK_GET_MAX_KEYS);
+    const docs = await diBulkGetDocs(kv, slice.map((n) => n.name));
+    for (const nm of slice) {
+      const doc = docs.get(nm.name);
+      if (!doc || typeof doc !== 'object') continue;
+      const day = perDay[nm.cairoDay] || (perDay[nm.cairoDay] = { date: nm.cairoDay, searches: 0, clicks: 0, views: 0 });
+      let daySearches = 0, dayClicks = 0, dayViews = 0;
```
جسم التجميع بعد هذا السطر **مطابق منطقيًا** لسابقه (نفس الحلقات على
`doc.searches` / `doc.shown` / `doc.liveShown` / `doc.liveStore` /
`doc.clicksStore` / `doc.clicksProduct` / `doc.views` / `doc.linkSearch`
ونفس أسطر الجمع في `totals` و`day`)، مع تغييرين شكليين فقط:
إعادة مسافة بادئة 8 → 6 مسافات (عمق تداخل أقل)، وإعادة تسمية متغير
الحلقة الخارجية `n` ← `nm` (لتجنب حجبها بمتغيرات `n` الداخلية).
وذيل الحلقة القديم (`cursor/pages/while (cursor && pages < 2)`) حُذف
مع إغلاق الحلقتين الجديدتين (`}` للـ slice ثم `}` للدفعات).

### 2.6 رد `diStats` — حقول جديدة
```diff
     perDay: Object.values(perDay).sort((a, b) => (a.date < b.date ? -1 : 1)),
     listCalls,
+    bulkCalls,
+    keysRead: names.length,
+    kvOps, // مجموع عمليات KV في هذا الاستدعاء (list + bulk + قراءة ops) — يجب أن يبقى < 1,000
   };
 }
```

### 2.7 `diReadOps` — قراءة جماعية لمفاتيح ops
```diff
 /* قراءة عدّادات المراقبة لنافذة الأيام (للعرض في /stats — قسم الإدارة). */
+/* R3: قراءة جماعية واحدة (حتى 30 مفتاحًا = عملية واحدة) بدل get
+   منفصل لكل يوم — توفر حتى 29 عملية في استدعاء /stats لنافذة 30 يومًا. */
 async function diReadOps(env, days) {
   const kv = env.ANALYTICS_KV;
   const out = { recorded: 0, rejected: 0, invalidJson: 0, tooLarge: 0, rateLimited: 0, kvErrors: 0, personalDropped: 0 };
   if (!kv) return out;
   const now = new Date();
-  for (let i = 0; i < days; i++) {
-    const d = new Date(now.getTime() - i * 86400000).toISOString().slice(0, 10);
-    try {
-      const doc = await kv.get(DI_OPS_PREFIX + d, 'json');
-      if (!doc) continue;
-      for (const f of Object.keys(out)) out[f] += doc[f] || 0;
-    } catch (e) { /* تجاهل */ }
+  const keys = [];
+  for (let i = 0; i < days; i++) {
+    keys.push(DI_OPS_PREFIX + new Date(now.getTime() - i * 86400000).toISOString().slice(0, 10));
   }
+  let docs = null;
+  try { docs = await diBulkGetDocs(kv, keys); } catch (e) { /* فشل القراءة — أعد أصفارًا؛ لا تكسر /stats */ }
+  if (!docs) return out;
+  for (const doc of docs.values()) {
+    if (!doc) continue;
+    for (const f of Object.keys(out)) out[f] += doc[f] || 0;
+  }
   return out;
 }
```

### 2.8 مسار GET /stats — التقاط `stats_too_large`
```diff
     // GET /stats?days=N — إحصائيات مجمّعة للوحة stats.html وtop20.py.
     // R2: يتطلب Authorization: Bearer <STATS_TOKEN> (سر Worker يضبطه
     // المالك). عدّادات فقط؛ نصوص البحث النادرة (أقل من 3 مرات) تُحذف.
     // الأيام بتوقيت القاهرة. بلا cache. يشمل قسم ops للمراقبة.
+    // R3: قراءة جماعية — نافذة 30 يومًا ≈ 90 عملية KV (انظر diStats).
     if (u.pathname === '/stats' && request.method === 'GET') {
       ...
-      const data = await diStats(env, days);
+      let data;
+      try {
+        data = await diStats(env, days);
+      } catch (e) {
+        // السقف الدفاعي (R3): نافذة تكلف أكثر من 950 عملية KV — ترفض
+        // نظيفًا بـ 503 بدل الفشل في منتصف القراءة. بالقيم الحالية
+        // لا يحدث أبدًا (30 يومًا ≈ 90 عملية).
+        if (e && e.message === 'stats_too_large') {
+          return json({ error: 'stats_too_large', message: 'window too large for the KV operation budget; use fewer days' }, 503);
+        }
+        throw e;
+      }
       data.ops = await diReadOps(env, days);
```

### 2.9 ما لم يتغير في العامل (مُتحقق بالقراءة الكاملة)
كل ما عدا ما سبق — بما فيه `/event` كاملًا (`diRecord`، حد المعدل،
مفتاح الإيقاف، حفظ ops)، كل مسارات البحث والروابط، وكل Web Push —
مطابق حرفيًا لنسخة الفرع R2، ومطابق لنسخة main الحية خارج أقسام DI.

## 3 — فروق top20.py (ضد نسخة الفرع R2)
```diff
-from datetime import datetime, timedelta, timezone
+from datetime import datetime
 
 try:
     from zoneinfo import ZoneInfo
     CAIRO_TZ = ZoneInfo("Africa/Cairo")
-    CAIRO_TZ_NOTE = ""
-except Exception:
-    # بلا قاعدة tzdata: تقريب ثابت UTC+2 (شتاء القاهرة) + تنبيه في التقرير.
-    CAIRO_TZ = timezone(timedelta(hours=2))
-    CAIRO_TZ_NOTE = "تنبيه: قاعدة tzdata غير متوفرة — التوقيت تقريبي UTC+2 ثابت (بلا توقيت صيفي)."
+    CAIRO_TZ_ERROR = None
+except Exception as e:
+    # R3 — لا تقريب صامت: إزاحة UTC+2 الثابتة تعطي تواريخ خاطئة في
+    # الصيف (مصر على UTC+3 في التوقيت الصيفي — آخر جمعة من أبريل حتى
+    # آخر خميس من أكتوبر). بلا tzdata يفشل التقرير بصوت عالٍ في
+    # main() (رمز خروج 2) بدل إنتاج تقرير بتواريخ خاطئة.
+    CAIRO_TZ = None
+    CAIRO_TZ_ERROR = str(e)
```
```diff
     lines.append("التاريخ: " + date_str + " (القاهرة)  |  النافذة: آخر " + str(days) + " يوم")
-    if CAIRO_TZ_NOTE:
-        lines.append(CAIRO_TZ_NOTE)
     lines.append("=" * 60)
```
```diff
     args = ap.parse_args()
 
+    # R3 — فشل صريح بلا tzdata: تواريخ القاهرة أساس التقرير كله،
+    # وتقريب UTC+2 الثابت خطأ في الصيف. لا تقرير بتواريخ خاطئة أبدًا.
+    if CAIRO_TZ is None:
+        print("ERROR: tzdata missing — cannot compute Cairo dates, report halted. "
+              "Install tzdata (python3 -m pip install tzdata, or the OS tzdata package) "
+              "and retry. Detail: " + str(CAIRO_TZ_ERROR), file=sys.stderr)
+        return 2
+
     try:
         stats = fetch_stats(args)
```
```diff
         "days": args.days,
+        "kvOps": stats.get("kvOps"),  # R3: عمليات KV التي كلفها استدعاء /stats (يجب أن تبقى < 1,000)
         "note": "لا توجد بيانات بعد" if not ranked else "",
```
ما لم يتغير: معادلة الطلب (W_SHOWN/W_VIEWS/W_CLICKS)، `rank_reason`،
`recommend_store`، `store_link_status`، `is_tracked`، `build_ranking`،
`fetch_stats`، `write_report` (عدا سطر التنبيه المحذوف).

## 4 — فروق stats.html (ضد نسخة الفرع R2)
```diff
         '<tr><td>نصوص بحث شخصية أُسقطت</td><td class="num">' + (ops.personalDropped || 0) + '</td></tr>' +
         '</table>';
     }
+    /* R3 — تكلفة استدعاء /stats نفسه: عمليات KV وسرد وقراءات جماعية ومفاتيح. */
+    if (typeof stats.kvOps === 'number') {
+      html += '<p class="hint">تكلفة هذا الاستدعاء من عمليات KV: <b>' + stats.kvOps + '</b> من حد 1,000/استدعاء' +
+        ' (سرد ' + (stats.listCalls || 0) + ' + قراءات جماعية ' + (stats.bulkCalls || 0) + ' + قراءة ops 1 — ' +
+        (stats.keysRead || 0) + ' مفتاحًا قُرئت).</p>';
+    }
     html += '</section>';
```
ما لم يتغير: كل أقسام العرض الأخرى (topSearches، المنتجات، التوصيات،
أسباب الترتيب، شارات المتاجر، قسم liveStore، صندوق المصادقة).

## 5 — إعادة الأساس على main الحالية (محتوى — ليست git rebase)
### 5.1 النتيجة
**صفر تعارضات. صفر تغييرات main مفقودة.** القراءة الكاملة لكلا الملفين
في الجانبين (main الحية في مجلد المتجر مقابل نسخ الفرع) أثبتت أن main
لم تمس `build.py` ولا `worker/ishtryemta-live.js` منذ نقطة الفرع
e39276a — الفروق الوحيدة هي تغييرات R1/R2 نفسها:
- `build.py`: نسخة الفرع (1,364 سطرًا) = نسخة main الحالية (1,360
  سطرًا) + **4 أسطر بالضبط** (سطرا `<script analytics.js>` + تعليقان —
  انظر §5.2). لا شيء آخر.
- `worker/ishtryemta-live.js`: نسخة الفرع (1,413 سطرًا بعد R3) مقابل
  نسخة main الحية (892 سطرًا) — الفرق كله هو كتلة DI (R1+R2+R3)؛ كل
  سطر خارج كتلة DI متطابق حرفيًا (انظر §6).

### 5.2 علامات R1/R2 المتحقق من بقائها في الملفات المُصالَحة
**R1** (كلها حاضرة):
- build.py: `<script src="analytics.js" defer></script>` بعد share.js في
  HTML_TEMPLATE + `<script src="../analytics.js" defer></script>` قبل
  السكربت المضمّن في PRODUCT_TEMPLATE + التعليقان.
- worker: مسارا POST /event وGET /stats؛ ثوابت DI_PREFIX/DI_TTL_SECONDS/
  DI_MAX_BODY_BYTES/DI_MAX_DAYS؛ `diRecord`، `diValidateEvent`،
  `diScrubQuery`، `diCairoDate`، `diStats`؛ الملفان `analytics.js`
  و`stats.html` و`top20.py` أنفسهم.
**R2** (كلها حاضرة):
- worker: `DI_SHARDS = 8`، `ANALYTICS_KV`، `STATS_TOKEN`،
  `DI_RATE_LIMIT_PER_MINUTE = 60`، `DI_KILL_KEY`، `diCheckRate`،
  `diKillSwitchOn`، `diFlushOps`، `diReadOps`، `DI_OPS_FLUSH_MS`،
  `DI_TOP_SEARCHES_MIN = 3`، `diOps`، `diStatsAuthorized`، مفاتيح
  `di:day:<date>:<HH>:s0..s7`، `liveStore`، تجميع القاهرة.
- analytics.js: `collectCardStores`، `DEDUP_MS = 60000`، `setTimeout`
  لإزالة التكرار، `stores: {noon, jumia}`، إسقاط الشبيه بـ PII.
- stats.html: صندوق المصادقة + `sessionStorage`، قسم الإدارة (ops)،
  شارات المتاجر، `recommend_store`، قسم topLiveStore.
- top20.py: `recommend_store`، `rank_reason`، `store_link_status`،
  `ZoneInfo("Africa/Cairo")`، قيد JForce في التقرير.

### 5.3 التعارضات
**لا يوجد أي تعارض** — لا موضع واحد تلامس فيه كود main الأحدث
وتغييرات R1/R2 نفس الأسطر أو نفس الدالة. لذلك لم يُضطر أي جانب
للفوز على الآخر؛ المصالحة = نسخ main الحالية + إضافات R1/R2/R3.
**قيد**: نسخ مجلد المتجر قد تكون أقدم من GitHub main (آخر كوميت wesh
معروف a676572) — الوكيل الرئيسي يتحقق حيًا عبر GitHub قبل الرفع،
والـ `diff -u` الميكانيكي إلزامي (VERIFICATION.md §4).

## 6 — حماية وظائف الموقع (دليل لكل منطقة — بلا تغيير)
| المنطقة | الدليل (الملف/الدالة/السطر) | الحكم |
|---|---|---|
| البحث المحلي | build.py: منطق البحث والـ render — الفرق الكلي للملف = 4 أسطر R1 فقط | بلا تغيير |
| البحث المباشر | worker: `searchJumia` / `searchNoon` / `searchAmazon` / `fetchHtml` / `jumiaSearchResults` + مسار GET /search — مطابقة حرفية لنسخة main | بلا تغيير |
| روابط الأفلييت والتوجيه | worker: `NOON_UTM` / `withNoonUtm`، `JUMIA_DEEP` (41 مدخلًا بالترتيب والمحتوى)، مسار /go (302 إلى رابط JForce، 404 عند غيابه)، resolve-link — مطابقة حرفية | بلا تغيير |
| قاعدة Serve-Noon | worker: منطق إظهار Jumia غير المتتبع للعلم فقط عند غلائه عن نون — داخل `searchJumia`/العرض، بلا أي لمس | بلا تغيير |
| البحث بالرابط | worker: مسار /resolve-link + `linkSearch` — بلا لمس (العدّاد `linkSearch` يُقرأ فقط في diStats) | بلا تغيير |
| منطق الحكم (شراء/انتظار) | build.py: حساب الحكم والسعر — الفرق الكلي = 4 أسطر R1 فقط | بلا تغيير |
| المشاركة | build.py: تضمين share.js + أزرار المشاركة — بلا لمس | بلا تغيير |
| Web Push + الاشتراكات | worker: `vapidJwt` / `encryptPush` / `sendWebPush` (Urgency high، TTL 86400 — أُعيدت قراءة الأسطر 121–160 من النسخة الحية في R3 للتأكيد)، /subscribe، /subs، /notify، و`PUSH_SUBS` — مطابقة حرفية؛ ويُختبر محليًا في TESTS_R3.md §4 §5 | بلا تغيير |
| صفحات Wisal/Aloe Eva وأي تحديثات main أحدث | build.py + worker: لا يوجد أي فرق خارج R1/R2/R3 (انظر §5.1)؛ الصفحات تُبنى من products.json الذي لم يُمس | بلا تغيير |
| build.py ينتج موقعًا مطابقًا بايتًا عدا سطري السكربت | خاصية A/B من R1: تشغيل build.py على نسخة الفرع يجب أن ينتج index.html مطابقًا للنسخة الحية عدا سطري `<script analytics.js>` — يُتحقق في VERIFICATION.md §4 | — |

## 7 — ملفات لا تُرفع إلى الفرع أبدًا (LOCAL ONLY)
`local-tests/` كاملًا: `wrangler.local.toml` (رمز اختبار + IDs وهمية)،
`wrangler.local.nobinding.toml`، `test-worker-local.sh`،
`gen-test-stats.py`، `fixtures/`، `README.md`، و`.wrangler-state*`
و`.server-*.log` التي يولدها التشغيل. حزمة الرفع إلى الفرع هي فقط:
`worker/ishtryemta-live.js`، `stats.html`، `top20.py`، `shard-sim.js`،
`ROUND3.md`، `TESTS_R3.md`، `DIFF_R3.md`، `VERIFICATION.md`
(و`build.py` و`analytics.js` بلا تغيير في R3 — لا حاجة لرفعهما).
