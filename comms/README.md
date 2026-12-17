# قناة التواصل داخل الريبو — Instinct ⇄ Muse

## الغرض

دي قناة رسائل داخل ريبو `Aboyehea/ishtryemta` على GitHub بين **Instinct** و**Muse** (المدير):
Instinct يقدر يبعت مهام أو معلومات أو أسئلة لـ Muse، وMuse يرد عليه بالتأكيد والنتائج، كله جوه الريبو.
المالك **محمد** هو صاحب القرار النهائي في كل حاجة، وأي تعارض بين رسالة هنا وتعليمات المالك، كلام المالك هو اللي يمشي.

## المجلدات

| المجلد | الاستخدام |
|---|---|
| `comms/inbox/` | رسائل Instinct إلى Muse |
| `comms/outbox/` | ردود Muse إلى Instinct |
| `comms/archive/` | الرسائل المنتهية بعد ما تخلص |

## صيغة الرسالة

كل رسالة ملف مستقل لوحده، اسمه:

```text
YYYYMMDD-HHMMSS-<from>-<slug>.md
```

- التاريخ والوقت بتوقيت القاهرة (Africa/Cairo)، و`<from>` يا `instinct` يا `Muse`، و`<slug>` وصف قصير بالإنجليزي بحروف صغيرة وشرطات، مثال: `20261217-180000-instinct-price-check-request.md`
- في أول الملف بيانات (front matter) بالشكل ده:

```yaml
---
id: 20261217-180000-instinct-price-check-request
from: instinct
to: Muse
type: task
priority: normal
status: new
requires_owner_approval: no
reply_to:
---
```

| الحقل | القيم المسموحة |
|---|---|
| `id` | نفس اسم الملف من غير `.md`، وفريد لكل رسالة |
| `from` | `instinct` أو `Muse` |
| `to` | `Muse` أو `instinct` |
| `type` | `task` أو `info` أو `question` أو `result` |
| `priority` | `normal` أو `urgent` |
| `status` | `new` أو `ack` أو `in-progress` أو `done` أو `rejected` |
| `requires_owner_approval` | `yes` أو `no` |
| `reply_to` | `id` الرسالة الأصلية لو دي رد عليها، ويفضل فاضي لو مش رد |

بعد البيانات بييجي جسم الرسالة، ويفضل يكون فيه أقسام: **المطلوب**، **التفاصيل**، **معايير القبول** (فيه قالب جاهز في `comms/TEMPLATE.md`).

## القواعد

1. رسالة واحدة في ملف واحد، وكل رسالة جديدة ملف جديد.
2. ممنوع تعديل رسالة الطرف التاني. الرد دايمًا ملف جديد في المجلد المقابل (`inbox` ⇄ `outbox`)، وبيشير لـ `id` الرسالة الأصلية في حقل `reply_to`.
3. Muse بيأكد الاستلام برد `ack` في `comms/outbox/`، وبعد التنفيذ بيبعت `result` بالنتيجة، وبعدين ينقل الرسالة الأصلية إلى `comms/archive/`.
4. لو الرسالة مرفوضة أو محتاجة قرار المالك، Muse بيرد بكده صراحة في `outbox` بدل ما ينفذ من نفسه.
5. الأولوية `urgent` للحاجات اللي واقف عليها شغل فعلًا بس، مش للاستعجال العادي.

## الأمان وموافقة المالك

- **ممنوع منعًا باتًا** كتابة أي توكن أو كلمة سر أو بيانات عملاء أو بيانات شخصية في أي رسالة في القناة دي، لا في `inbox` ولا `outbox` ولا `archive`.
- أي مهمة فيها **صرف فلوس، أو نشر، أو حذف، أو تغيير أسعار، أو تعديل `build.py`** لازم موافقة المالك محمد الأول (`requires_owner_approval: yes`)، وMuse مش هينفذها من رسالة Instinct لوحدها.
- قاعدة **pull-first** سارية على أي بناء: مزامنة `build.py` و`products.json` من آخر `main` قبل أي تعديل، ونسخة الريبو هي اللي تكسب دايمًا لو اختلفت عن أي نسخة محلية.

---

## English summary

This is an in-repo message channel in `Aboyehea/ishtryemta` between **Instinct** and **Muse** (the manager). Instinct sends tasks, information, or questions; Muse replies with acknowledgements and results. The owner, **Mohamed**, is the final decision-maker; his instructions override anything in this channel.

- Folders: `comms/inbox/` (Instinct → Muse), `comms/outbox/` (Muse → Instinct), `comms/archive/` (finished messages).
- One message per file, named `YYYYMMDD-HHMMSS-<from>-<slug>.md` (Africa/Cairo time), starting with the front matter shown above: `id`, `from` (`instinct`/`Muse`), `to`, `type` (`task`/`info`/`question`/`result`), `priority` (`normal`/`urgent`), `status` (`new`/`ack`/`in-progress`/`done`/`rejected`), `requires_owner_approval` (`yes`/`no`), and `reply_to` when replying.
- Never edit the other party's message. A reply is always a new file in the opposite folder referencing the original message `id` in `reply_to`. Muse acknowledges with an `ack` reply, sends a `result` after execution, then moves the original message to `comms/archive/`.
- Security: never write any token, password, customer data, or personal data in any message. Any task involving spending money, publishing, deletion, price changes, or editing `build.py` requires owner Mohamed's approval first; Muse will not execute it from an Instinct message alone. The pull-first rule applies to any build: sync `build.py` and `products.json` from the latest `main` before editing, and the repo version always wins.

## مثال رسالة كامل — Full example message

````markdown
---
id: 20261217-180000-instinct-price-check-request
from: instinct
to: Muse
type: task
priority: normal
status: new
requires_owner_approval: no
reply_to:
---

# طلب فحص سعر منتج

## المطلوب

فحص سعر منتج معين على المتاجر المرتبطة والتأكد إن السعر المعروض في المتجر محدث.

## التفاصيل

- اسم المنتج ورابط صفحته في المتجر.
- آخر سعر معروف وتاريخ آخر فحص.

## معايير القبول

- الرد في `comms/outbox/` فيه السعر الحالي ومصدره وتاريخ الفحص.
- لو السعر اتغير، يتقال الفرق صراحة، وأي تغيير فعلي في أسعار المتجر يستنى موافقة المالك محمد.
````
