# TESTS_R3 — إجراءات اختبار الجولة الثالثة
# تاريخ: 2026-12-07 — الفرع: feature/demand-affiliate-intel
# النشر ممنوع؛ الاختبارات الحية (LIVE) غير قابلة للتنفيذ في R3 (انظر §6).

## 1 — تصنيف الاختبارات (ملزم — لا يُخلط بينها أبدًا)
| الصنف | ما يدخل فيه | ما لا يدخل فيه |
|---|---|---|
| **LOCAL** | `node --check` ، `py_compile` ، shard-sim.js ، wrangler dev --local + curl ضد localhost ، top20.py على بيانات اختبار ، diffs ثابتة ، فحص Intl في Node | أي شيء على Cloudflare |
| **SIMULATION** | shard-sim.js فقط (محاكاة تزامن في الذاكرة) | — |
| **LIVE** | فقط ما نُفّذ فعلًا على Cloudflare **بالنسخة R3 الجديدة** | **لا شيء في R3** — النشر ممنوع، فكل اختبار حي يبقى **غير منفَّذ** مع السبب الحرفي: «requires a Cloudflare deploy, awaiting user approval» |

> قاعدة: نتيجة محلية موسومة بأنها حية = تقرير كاذب. لا تُشغَّل الاختبارات
> الحية، ولا تُختلق نتائجها، ولا تُنسب نتيجة محلية إلى Cloudflare.

## 2 — فحوصات ثابتة (LOCAL)
```bash
cd ~/workspace/goals/ishtryemta-com/files/store-demand-intel/
node --check worker/ishtryemta-live.js
node --check analytics.js
node --check shard-sim.js
python3 -m py_compile top20.py local-tests/gen-test-stats.py build.py
```
المتوقع: كل الأوامر ترجع رمز خروج 0 بلا مخرجات (py_compile صامت عند النجاح).

## 3 — محاكاة التجزئة (SIMULATION)
```bash
cd ~/workspace/goals/ishtryemta-com/files/store-demand-intel/
node shard-sim.js
```
المتوقع: سطران — `shards=1 ... avg lost=~198` و`shards=8 ... avg lost=~184`
(في دفعة متزامنة كاملة: الناجون مع 8 أجزاء ≈ 8 أضعاف الناجين مع جزء
واحد — 2 من 200 ← ~16 من 200 — والفقد ينخفض قليلًا فقط 198 ← ~184؛
ادعاء «الفقد ÷8» ينطبق على احتمال التصادم في حركة متباعدة زمنيًا
لا على دفعة متزامنة كاملة؛ الأرقام المطلقة عشوائية وتتغير كل تشغيل).
يثبت: التجزئة تضاعف الناجين في نموذج قراءة-تعديل-كتابة متزامن.
لا يثبت: سلوك KV الحقيقي (اتساق نهائي، انتشار بين الحواف، حد
1 كتابة/ثانية/مفتاح) — ذلك يحتاج اختبارًا حيًا (§6، غير منفَّذ).

## 4 — مجموعة العامل المحلي (LOCAL) — `local-tests/test-worker-local.sh`
```bash
cd ~/workspace/goals/ishtryemta-com/files/store-demand-intel/
bash local-tests/test-worker-local.sh
```
المتطلبات: node 18+ ، npx wrangler v4.20250321.1+ (أول إصدار يدعم
القراءة الجماعية في Miniflare — PR #8623)، python3 ، curl. يرفع
السكربت خادم `wrangler dev` (إعداد `local-tests/wrangler.local.toml`،
منفذ 8787، حالة محلية في `local-tests/.wrangler-state`) ويوقفه عند
الخروج. **لا يستخدم `--remote` أبدًا** — أي أمر wrangler بلا `--local`
أو بلا هذا الإعداد قد يلمس بيانات حية؛ راجع السكربت قبل التشغيل.

| § | الاختبار | النتيجة المتوقعة |
|---|---|---|
| §1 | فيض 70 حدثًا في دقيقة | 200s=60 ثم 429s=10 بالضبط (حد 60/دقيقة/isolate) |
| §2 | POST /event بحث/فتح/ضغطة | 200 + `{"ok":true}` لكل منها (لا حقل recorded في رد النجاح؛ `recorded:false` يظهر فقط عند غياب الـ binding؛ الضغطة تحتاج `kind` من `buy`/`store`/`fallback` كما يرسلها analytics.js فعلًا) |
| §2 | GET /stats برمز صحيح | 200 + ok:true |
| §2 | GET /stats برمز خاطئ / بلا رمز | 401 في الحالتين |
| §2 | عدد عمليات KV days=7 | `kvOps == listCalls + bulkCalls + 1` و`kvOps <= 950` |
| §2 | عدد عمليات KV days=30 | `listCalls == 31` و`kvOps <= 950` و`kvOps == listCalls + bulkCalls + 1` |
| §3 | نفس البحث مرتين متتاليتين | `totals.searchEvents` **+2** — العامل يسجّل كل ما يصله؛ إزالة التكرار ضمانة عميل في analytics.js (تُختبر في المتصفح، §5) وليست سلوك خادم |
| §3 | دلو القاهرة | perDay في days=1 يحوي تاريخ اليوم بتوقيت القاهرة (`TZ=Africa/Cairo date +%F`) |
| §4 | حدود Intl | `2026-01-15T23:30Z → 2026-01-16` (شتاء +2)، `2026-07-15T21:30Z → 2026-07-16` (صيف +3)، `2026-07-15T20:30Z → 2026-07-15`، `2026-01-15T21:30Z → 2026-01-15` — فحص محلي لسلوك الـ API الذي تستخدمه `diCairoDate`، لا للعامل نفسه |
| §5 | Web Push لم يُمس | POST /subscribe بجسم `{"subscription":{...}}` (الاشتراك داخل حقل subscription — بدونه يرد 400) → ok:true؛ GET /subs → count ≥ 1 |
| §6 | مفتاح الإيقاف di:kill | يُضبط قبل تشغيل الخادم (الفحص مخزَّن 60 ثانية) → /event يرد **503 `{"error":"analytics_paused"}`** (وليس 200)؛ بعد حذفه وإعادة التشغيل → 200 `{"ok":true}` |
| §7 | غياب ANALYTICS_KV (إعداد بلا binding، منفذ 8788) | /event يرد 200 `{"ok":true,"recorded":false}`؛ /stats يرد 503 analytics_not_configured |
| — | النتيجة النهائية | `RESULT: PASS=<n> FAIL=0`؛ أي FAIL يوقف القبول حتى يُفحص |

ملاحظات التنفيذ:
- السكربت يعيد تشغيل الخادم بين المراحل لأن حد المعدل وفحص di:kill
  حالتان في ذاكرة الـ isolate (لا انتظار 60 ثانية).
- `stop_server` يقتل شجرة عمليات wrangler كاملة (npx + node +
  workerd) ثم أي مستمع باقٍ على المنفذ، ويتحقق أن المنفذ تحرر —
  قتل الغلاف وحده يترك workerd مستمعًا فيظن التشغيل التالي أن
  الخادم الجديد يعمل بينما الطلبات تصل إلى خادم قديم (حدّ معدل
  مستنفد، كاش di:kill قديم). و`start_server` يرفض البدء إن كان
  المنفذ مشغولًا أصلًا بدل فحص جاهزية ينجح ضد خادم قديم.
- أمر `wrangler kv key put/delete di:kill` يستخدم `--local` + نفس
  `--persist-to` الذي يستخدمه خادم dev — بلا ذلك يكتب في مخزن آخر.
- إن فشل `npx wrangler dev` بالقراءة الجماعية (Miniflare قديم)، حدّث
  wrangler أولًا (`npx wrangler --version` يجب أن يكون ≥ 4.20250321.1)
  ثم أعد التشغيل؛ لا تستبدل الكود بإصدار بلا دفعات.

## 5 — اختبار top20.py (LOCAL)
### 5.1 على بيانات اختبار واقعية
```bash
cd ~/workspace/goals/ishtryemta-com/files/store-demand-intel/
python3 local-tests/gen-test-stats.py
python3 top20.py --stats-file local-tests/fixtures/test-stats.json \
  --products local-tests/fixtures/test-products.json --days 7 \
  --out-dir /tmp/top20-test
```
المتوقع (انظر `gen-test-stats.py` — الترتيب محسوب يدويًا):
- `top20.json: 5 منتجًا` و`يحتاجون روابط: 2`؛ `kvOps: 11`.
- الترتيب: 1) فريش 57 (الأعلى فتحات صفحة) — توصية جوميا، أقل سعر 17540؛
  2) ساوندكور 45 (الأعلى فتحات صفحة) — بلا توصية، أقل سعر 1181؛
  3) أريستون 35 (الأعلى ظهورًا في البحث) — توصية جوميا، أقل سعر 3979؛
  4) ريدمي 32 (الأعلى فتحات صفحة) — توصية نون (تعادل الظهور 6=6 يُحسم
  بضغطات المتجر: نون 11 > جوميا 4)، بلا سعر متتبَّع؛
  5) هواوي 18 (الأعلى ظهورًا في البحث) — توصية جوميا، `in_catalog: false`
  والاسم هو الـ slug نفسه، بلا سعر متتبَّع.
- `needsLink` = [ريدمي، هواوي] بهذا الترتيب.
- التقرير النصي يحوي نفس الأرقام + سطر قيد JForce (20 رابطًا/يوم).

### 5.2 مسار الفشل الصريح بلا tzdata (LOCAL)
```bash
mkdir -p /tmp/empty-tzdir
PYTHONTZPATH=/tmp/empty-tzdir python3 top20.py --stats-file local-tests/fixtures/test-stats.json \
  --products local-tests/fixtures/test-products.json --days 7 --out-dir /tmp/top20-test
echo "exit=$?"
```
المتوقع: رمز خروج **2**، وstderr يحوي الحرف:
`ERROR: tzdata missing — cannot compute Cairo dates, report halted.`
ولا يُكتب أي `top20.json` أو تقرير جديد في `/tmp/top20-test` من هذا
التشغيل. (PYTHONTZPATH فارغ يجعل ZoneInfo يخفق في إيجاد Africa/Cairo —
محاكاة غياب tzdata دون لمس النظام. ملاحظة مصحَّحة في R3: المتغير
TZDIR يخص مكتبة C ولا يؤثر على zoneinfo في بايثون؛ المتغير الصحيح
هو PYTHONTZPATH.)

### 5.3 فحص صحة المنطقة في التشغيل العادي
في التشغيل العادي (§5.1)، تحقق أن `top20.json` يحوي
`"timezone": "Africa/Cairo"` وأن `generated_at` بتوقيت القاهرة الصحيح
(قارنه بـ `TZ=Africa/Cairo date -Iseconds`). في الشتاء الفرق عن UTC
ساعتان؛ في الصيف ثلاث — zoneinfo يقرر، لا الكود.

## 6 — خطة اختبار stats.html في المتصفح (LOCAL عبر نفق محلي)
الهدف: لوحة stats.html تعرض بيانات /stats المحلي + سطر تكلفة kvOps.
الخطوات (مهمة متصفح — ينفذها الوكيل الرئيسي):
1. شغّل الخادم المحلي كما في §4 (منفذ 8787) وسجّل بضعة أحداث عبر
   `curl` (أو شغّل `test-worker-local.sh` أولًا — يترك بيانات).
2. افتح `stats.html` من مجلد العمل في المتصفح (ملف محلي — يطلب
   `/stats` من `http://127.0.0.1:8787`؟ تحقق من عنوان URL الذي
   تستخدمه الصفحة في الكود قبل الفتح: إن كانت تشير إلى النطاق الحي،
   فالاختبار المحلي يتطلب تعديلًا مؤقتًا في نسخة محلية فقط — لا تعدّل
   نسخة الفرع — أو استخدم نفقًا يجعل localhost متاحًا للمتصفح السحابي).
3. أدخل الرمز `test-token-local-only` في صندوق المصادقة.
4. اختر نافذة 7 أيام ثم 30 يومًا. المتوقع: جدول topSearches، جدول
   المنتجات، قسم الإدارة، وسطر «تكلفة هذا الاستدعاء من عمليات KV»
   بقيمة kvOps مطابقة لرد /stats (17 أو أقل لـ 7 أيام في بيانات
   الاختبار؛ 90 كحد أقصى لـ 30 يومًا مشبعة).
5. جرّب رمزًا خاطئًا: المتوقع رسالة عدم مصادقة، لا بيانات.
**إن كان localhost غير متاح من المتصفح السحابي**: لا تختلق نتيجة
ناجحة. البديل الصادق: (أ) التقاط لقطة للصفحة مفتوحة محليًا إن أمكن،
(ب) أو الاكتفاء بفحص `node --check`-للصفحة؟ لا — stats.html ليست JS.
البديل المقبول: قراءة الكود الذي يبني سطر kvOps (سطر واحد مضاف في R3)
+ الاعتماد على اختبار /stats في §4 الذي يثبت أن الحقول موجودة في
الرد. سجّل في التقرير أي طريق سُلك وأي خطوة بقيت بلا تنفيذ.

### 6.1 اختبار إزالة التكرار في analytics.js (متصفح — LOCAL)
الـ dedup ضمانة عميل (60 ثانية): افتح صفحة منتج محلية تحمّل
analytics.js، نفّذ البحث نفسه مرتين خلال 60 ثانية، ثم اقرأ
`/stats?days=1` — المتوقع: searchEvents يزيد **1** فقط. بعد 60
ثانية، كرر البحث — المتوقع: يزيد 1 أخرى. هذا الاختبار يحتاج صفحة
متجر محلية مبنية بـ build.py (انظر VERIFICATION.md §4) + متصفحًا
يستطيع الوصول إلى localhost؛ إن تعذّر، يُسجَّل غير منفَّذ مع السبب.

## 7 — اختبارات لا يمكن تشغيلها في R3 (مع السبب الدقيق)
| الاختبار | السبب |
|---|---|
| LIVE: POST /event + GET /stats على Cloudflare بالنسخة R3 | requires a Cloudflare deploy, awaiting user approval |
| LIVE: حد المعدل 429 على Cloudflare (فيض حقيقي) | requires a Cloudflare deploy, awaiting user approval |
| LIVE: مفتاح الإيقاف di:kill على Cloudflare | requires a Cloudflare deploy, awaiting user approval |
| LIVE: غياب ANALYTICS_KV على Cloudflare | requires a Cloudflare deploy, awaiting user approval |
| LIVE: حدود القاهرة 23:30 UTC على Cloudflare (حدث حي) | requires a Cloudflare deploy, awaiting user approval |
| LIVE: stats.html ضد النطاق الحي | requires a Cloudflare deploy, awaiting user approval |
| LIVE: استهلاك KV الفعلي للحساب (قراءات/كتابات/سرد) | يحتاج قراءة لوحة Cloudflare (بلا نشر، لكنه فحص حساب — يسجَّل كإجراء منفصل للمالك) |
| LIVE: عدد Cron triggers المستخدمة (من 5) | يحتاج قراءة لوحة Cloudflare |
| SIMULATION إضافي: تزامن KV الحقيقي (انتشار الحواف، 1 كتابة/ثانية/مفتاح) | لا يمكن محاكاته محليًا بأمانة؛ يحتاج حملًا حيًا |

## 8 — قائمة تحقق قبل الرفع (للوكيل الرئيسي — من R2 مع تحديث R3)
- [ ] `node --check` على worker + analytics.js + shard-sim.js (§2).
- [ ] `python3 -m py_compile` على top20.py + gen-test-stats.py + build.py (§2).
- [ ] `node shard-sim.js` (§3).
- [ ] `bash local-tests/test-worker-local.sh` — النتيجة PASS كاملة (§4).
- [ ] اختبار top20.py على البيانات (§5.1) + مسار tzdata (§5.2).
- [ ] خطة المتصفح (§6) أو تسجيل ما تعذّر مع السبب.
- [ ] `diff -u` لكل ملف معدَّل ضد الأصل الحي (إلزامي — VERIFICATION.md §4).
- [ ] تشغيل build.py ومقارنة index.html (المتوقع: سطرا السكربت فقط).
- [ ] تأكيد عدم وجود أي ملف من `local-tests/` في حزمة الرفع (انظر DIFF_R3.md §5).
- [ ] الاختبارات الحية: **تبقى غير منفَّذة** حتى موافقة المالك على النشر.
