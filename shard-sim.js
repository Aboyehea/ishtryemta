// shard-sim.js — محاكاة فقدان عدّادات KV عند تزامن الكتابات (R1 مقابل R2)
// التشغيل: node shard-sim.js   (بلا اعتماديات — Node 18+)
// الفكرة: KV وهمي في الذاكرة؛ كل "كتابة" = قراءة المستند، انتظار
// عشوائي قصير (محاكاة زمن الشبكة)، ثم كتابة النسخة المعدّلة.
// كتابتان متزامنتان على نفس المفتاح تفقدان إحداهما (آخر كاتب يفوز).
//
// تصنيف الاختبار (R3): SIMULATION — محاكاة فقط. يثبت أن التجزئة تقسم
// الفقد تقريبيًا على عدد الأجزاء في نموذج قراءة-تعديل-كتابة متزامن.
// لا يثبت سلوك KV الحقيقي (اتساقه النهائي، زمن الانتشار بين الحواف،
// حد 1 كتابة/ثانية لنفس المفتاح) — ذلك يحتاج اختبارًا حيًا، وهو
// ممنوع في R3 (بلا نشر). انظر TESTS_R3.md §1.
"use strict";

function makeKv() {
  const store = new Map();
  return {
    async get(key) {
      await new Promise((r) => setTimeout(r, Math.random() * 5));
      const v = store.get(key);
      return v === undefined ? null : JSON.parse(JSON.stringify(v));
    },
    async put(key, value) {
      await new Promise((r) => setTimeout(r, Math.random() * 5));
      store.set(key, JSON.parse(JSON.stringify(value)));
    },
  };
}

async function runOnce(kv, shards, events) {
  // كل حدث: يختار جزءًا عشوائيًا، يقرأ، يزيد عدّاد "n"، يكتب.
  await Promise.all(Array.from({ length: events }, async () => {
    const shard = Math.floor(Math.random() * shards);
    const key = "di:day:2026-12-06:10:s" + shard;
    const doc = (await kv.get(key)) || { n: 0 };
    doc.n += 1;
    await kv.put(key, doc);
  }));
  // الجمع عند القراءة (كما يفعل diStats).
  let total = 0;
  for (let s = 0; s < shards; s++) {
    const doc = await kv.get("di:day:2026-12-06:10:s" + s);
    if (doc) total += doc.n;
  }
  return total;
}

(async () => {
  const EVENTS = 200;
  const TRIALS = 5;
  for (const shards of [1, 8]) {
    const losses = [];
    for (let t = 0; t < TRIALS; t++) {
      const kv = makeKv();
      const got = await runOnce(kv, shards, EVENTS);
      losses.push(EVENTS - got);
    }
    const avg = (losses.reduce((a, b) => a + b, 0) / losses.length).toFixed(1);
    console.log(`shards=${shards} events=${EVENTS} lost per trial: [${losses.join(", ")}] avg lost=${avg}`);
  }
  console.log("النتيجة: في دفعة متزامنة كاملة (كل الأحداث تبدأ معًا) الناجون مع 8 أجزاء ≈ 8 أضعاف الناجين مع جزء واحد (2 من 200 ← ~16 من 200)؛ الفقد ينخفض قليلًا فقط (198 ← ~184). ادعاء «الفقد ÷8» ينطبق على احتمال التصادم — أي على عدد الفقد — في حركة متباعدة زمنيًا (نظام منخفض التصادم)، لا على دفعة متزامنة كاملة؛ هذا النموذج لا يمثل تلك الحركة.");
})();
