# BrowserPS5 على 14.23 — الحل العملي

> ملف جديد مستقل يجمع كل ما توصلت له: البحث، سبب الفشل، طريقة الحل، وما تم بناؤه وتجريبه فعليًا.

## الخلاصة

BrowserPS5 الرسمي ما يشتغل على 14.23 مو لأن WebKit خربان، بل لأن العنوان يحاول يرسل `browser.elf` كامل (14.9 ميجا) عبر المنفذ 9021 إلى elfldr، وهذا المنفذ على 14.23 يموت بعد نقل ~130–147KB فقط (موثق في BreadJS/elnino#53).

الحل العملي:

1. **ما نرسل الملف عبر الشبكة أبدًا** — نرسل سطر نصي واحد `file:/data/homebrew/PPSA97024/browser.elf`، وelfldr يقرأ الملف من القرص بنفسه ويشغّله.
2. **نغلّف العنوان كصورة `BrowserPS5.exfat`** على طريقة Overdrive (exFAT بكتل 64K، جذر الصورة = محتويات مجلد `PPSA97024`) فيلتقطها ShadowMount+ ويعرضها في الشاشة الرئيسية.
3. **نثبّت `/user/homebrew` مرة واحدة** (المكتبات والخطوط وSSL) لأنه ما يقدر يكون داخل صورة العنوان.

WebKit نفسه **ما تغيّر ولا حرف**. هذا أهم شرط: ما استبدلنا المحرك بـReact ولا بأي متصفح ثاني.

---

## لماذا Overdrive يشتغل على 14.23 وBrowserPS5 لا؟

| | Overdrive | BrowserPS5 |
|---|---|---|
| المحرك | React/QuickJS (بدون WebKit أصلًا) | WebKit 627.1.7 كامل |
| اللي يرسله لـ9021 | ملف صغير (helper) | `browser.elf` = 14,933,600 بايت |
| طريقة التثبيت | صورة `.exfat` يركّبها ShadowMount+ | مثبّت `BrowserPS5.elf` = 116MB عبر 9021 |
| عند كل فتح | ما يحتاج إرسال شيء كبير | العنوان يرسل `browser.elf` ثم ينتظر على 9050 |

نجاح Overdrive يثبت إن elfldr وShadowMount+ يشتغلون على 14.23، **ولا يثبت** إن WebKit متوافق — لأن Overdrive ما يستخدم WebKit أصلًا.

BrowserPS5 يتوقف بعد شاشة التحميل لأن التسلسل ينهار قبل ما WebKit يبدأ:

1. العنوان يتصل بـ`127.0.0.1:9050` — ما أحد يستمع.
2. يقرأ `/app0/browser.elf` ويرسله خام إلى `127.0.0.1:9021`.
3. الاتصال ينقطع بعد ~130–147KB (سلوك 14.23 الموثق).
4. العنوان يكتب `FAIL sending /app0/browser.elf to elfldr: N of M bytes` في `browser-title.txt` ويخرج بعد شاشة التحميل.

والمثبّت الرسمي (110MB) يفشل لنفس السبب، وهذا معنى «ما يتعرف ولا يتثبت» كـELF.

---

## ما تم بناؤه وتجريبه فعليًا في هذا المستودع

| العنصر | الحالة | الدليل |
|---|---|---|
| صورة `BrowserPS5.exfat` (242MB) من حزمة rc17 الرسمية | ✅ مبنية | `fsck.exfat -n` → `clean. directories 5, files 25` |
| كاتب exFAT نقي `tools/exfat_image.py` | ✅ يعمل بدون mount وبدون root | كتب صورة حقيقية واجتازت fsck كاملة |
| سكربت تشغيل فوري `file:` بدون تعديل الـeboot | ✅ جاهز | `tools/start-via-fileuri.ps1` و`.sh` |
| باتش مصدري نظيف لـ`start_browser()` | ✅ مكتوب ويُطبَّق نظيفًا | `patches/0001-title-file-uri-boot.patch` |
| بناء كامل من rc17 الرسمي | ✅ جاهز | `tools/build-all.sh` |
| GitHub Actions على طريقة Overdrive | ✅ جاهز | `.github/workflows/build-exfat.yml` |
| اختبار على جهاز حقيقي 14.23 | ⏳ باقي خطوة المستخدم | الخطوات تحت |

الصورة نفسها (242MB) ما تُرفع للمستودع، تُبنى محليًا بـ`build-all.sh` أو من تبويب Actions.

### لماذا كاتب exFAT خاص؟

mtools ما يدعم exFAT أصلًا (`non DOS media`)، و`mount`/FUSE ما تشتغل في كل البيئات. فكتبت `exfat_image.py` ببايثون نقي يكتب قطاع الإقلاع والـFAT والـbitmap وجدول الأحرف الكبيرة والإدخالات مباشرة حسب مواصفة Microsoft، وبنفس تنسيق صورة Overdrive: كتل 64K، والتسمية `BROWSERPS5`، وجذر الصورة = محتويات مجلد العنوان (`eboot.bin`، `browser.elf`، `sce_sys/`، `fonts/`...).

---

## طريقة الاستخدام على جهازك (14.23)

### تحتاجه على الجهاز

- ElNino (أو elfldr على 9021 يدعم `file:` URI).
- kstuff + ShadowMountPlus.
- الحاسب والجهاز على نفس الشبكة.

### الخطوة 1 — ابنِ الحزمة

محليًا:

```bash
bash tools/build-all.sh
```

أو من GitHub: تبويب **Actions** ← `Build BrowserPS5.exfat (14.23)` ← **Run workflow**، وبعدها نزّل artifact اسمه `BrowserPS5-14.23`.

الناتج:

- `dist/BrowserPS5.exfat` — صورة العنوان.
- `dist/user-homebrew.zip` — ملفات التشغيل المشتركة.

### الخطوة 2 — ثبّت `/user/homebrew` مرة واحدة

عبر FTP فك ضغط `user-homebrew.zip` على الجهاز بحيث تصير الملفات تحت `/user/homebrew/...` (lib، browserps5-rn، etc/ssl، الخطوط، adblock، pdfjs). هذه ما تكون داخل صورة الـexFAT لأن ShadowMount+ يركّب مجلد العنوان فقط.

### الخطوة 3 — حط صورة العنوان

انسخ `BrowserPS5.exfat` إلى `USB:/homebrew` أو `/data/homebrew`. ShadowMount+ بيلتقطها ويعرض «BrowserPS5 RN» في الشاشة الرئيسية.

### الخطوة 4 — شغّل (بدون تعديل أي ملف رسمي)

من الحاسب، سطر واحد يخلي elfldr يشغّل `browser.elf` من القرص:

ويندوز (PowerShell):

```powershell
.\tools\start-via-fileuri.ps1 -Ip 192.168.1.50
```

لينكس / ماك:

```bash
bash tools/start-via-fileuri.sh 192.168.1.50
```

`browser.elf` بيستمع على 9050 ثم يفتح العنوان بنفسه. بعدها افتح «BrowserPS5 RN» من الشاشة الرئيسية — العنوان بيلقى الـUIProcess جاهز على 9050 وما يحتاج يرسل شيء.

### الخطوة 5 — إن ما اشتغل، اقرأ السبب

- `/data/homebrew/PPSA97024/browser-title.txt` — سبب خروج العنوان حرفيًا.
- `/app0/browser-run.txt` (داخل مجلد العنوان) — سجل المتصفح.
- أرسل `BrowserPS5-check.elf` الرسمي (112KB، صغير فيعدي من 9021) بأداة الإرسال المعتادة، واقرأ `/data/homebrew/PPSA97024/BrowserPS5-check.txt` — يوريك هل elfldr يستجيب وهل الملفات موجودة.

---

## الإصلاح الدائم (لمن يعيد بناء العنوان من المصدر)

الملف `patches/0001-title-file-uri-boot.patch` يعدّل دالة `start_browser()` في `poc/browser/title/title.cpp` من مستودع BrowserPS5 الأصلي: بدل قراءة `browser.elf` وإرساله عبر السوكت (وهذا اللي يفشل على 14.23)، العنوان ينسخ الملف محليًا إلى `/data/homebrew/browserps5-rn/browser.elf` ثم يرسل `file:/data/homebrew/browserps5-rn/browser.elf` سطرًا واحدًا. النسخ محلي فما يمر بالشبكة أصلًا.

```bash
cd BrowserPS5/poc/browser/title   # نسخة من المستودع الأصلي
patch -p1 < ../../patches/0001-title-file-uri-boot.patch
bash build.sh                      # بنفس طريقة المستودع الأصلي
```

لا شيء ثاني يتغير — WebKit وكل الميزات الأصلية تبقى كما هي.

---

## ملفات المستودع

| الملف | وش يسوي |
|---|---|
| `BrowserPS5-14.23.md` | هذا الملف — كل النتائج والحل في مكان واحد |
| `README.md` | التقرير التقني الكامل + تعليمات الاستخدام |
| `STATUS.md` | ملخص حالة المشروع |
| `tools/exfat_image.py` | كاتب exFAT نقي ببايثون (بدون mount) |
| `tools/extract-release-pack.py` | استخراج الحزمة الداخلية من `BrowserPS5.elf` الرسمي (338 ملف) |
| `tools/build-all.sh` | بناء `BrowserPS5.exfat` + `user-homebrew.zip` من rc17 الرسمي |
| `tools/start-via-fileuri.ps1` / `.sh` | تشغيل فوري عبر `file:` URI بدون تعديل الـeboot |
| `patches/0001-title-file-uri-boot.patch` | إصلاح مصدري نظيف لدالة `start_browser()` |
| `.github/workflows/build-exfat.yml` | بناء تلقائي في GitHub Actions |

---

## حدود صريحة

- **ما فيه ضمان 100%**: WebKit نفسه ما انختبر رسميًا على 14.23. الحل يعالج نقطة الفشل الموثقة (نقل 9021)، والتجربة على جهازك هي الحكم النهائي.
- **exFAT وحده ما يكفي**: لازم `/user/homebrew` تنسخ مرة واحدة، ولازم `browser.elf` يتشغّل بـ`file:` (بالسكربت أو بالباتش).
- **ps5-react ما ينفع كمحرك**: ما فيه WebKit إطلاقًا؛ أخذنا من Overdrive طريقة التغليف والبناء فقط، والمحرك الأصلي بقي كما هو.

---

## مراجع سريعة

- Overdrive: https://github.com/MyLuxy/overdrive
- BrowserPS5 الأصلي: https://github.com/ramalhoboss/BrowserPS5
- إصدار rc17: https://github.com/ramalhoboss/BrowserPS5/releases/tag/v1.0.0-rc17
- مشكلة نقل elfldr على 14.23: https://github.com/BreadJS/elnino/issues/53
- ElNino: https://github.com/BreadJS/elnino
- elfldr: https://github.com/ps5-payload-dev/elfldr
- ShadowMountPlus: https://github.com/drakmor/ShadowMountPlus
