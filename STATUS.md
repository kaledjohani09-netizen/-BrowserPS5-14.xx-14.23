# حالة المشروع — BrowserPS5 على 14.23

آخر تحديث: 2026-12-26

## الخلاصة في سطرين

ps5-react لا يصلح كإطار لمحرك ويب (لا يوجد فيه WebKit إطلاقًا)، لكن طريقة Overdrive في التغليف (صورة exFAT بكتل 64K جذرها محتويات مجلد العنوان + GitHub Actions) صالحة. الصورة وحدها لا تكفي: على 14.23 إرسال `browser.elf` (14.9MB) عبر elfldr على 9021 يفشل بعد ~130–147KB (BreadJS/elnino#53)، فالحل هو طلب `file:` URI قصير بدل إرسال الملف.

## ما تم بناؤه وتجريبه فعليًا

| العنصر | الحالة | الدليل |
|---|---|---|
| صورة `BrowserPS5.exfat` (242MB، 64K clusters) من حزمة rc17 الرسمية | ✅ مبنية ومفحوصة | `fsck.exfat -n` → `clean. directories 5, files 25` |
| كاتب exFAT نقي ببايثون (`tools/exfat_image.py`) | ✅ يعمل بدون mount/root/mtools | صورة حقيقية اجتازت fsck كاملًا |
| باتش مصدري `start_browser()` → `file:` URI | ✅ مكتوب ومُتحقق أنه يُطبَّق نظيفًا | `patches/0001-title-file-uri-boot.patch` (53+ / 26−) |
| سكربت تشغيل فوري بدون تعديل الـeboot | ✅ جاهز (PowerShell + sh) | `tools/start-via-fileuri.ps1` / `.sh` |
| خط بناء كامل (`tools/build-all.sh`) | ✅ جاهز | ينزّل rc17، يستخرج 338 ملفًا، يبني exFAT + `user-homebrew.zip` |
| GitHub Actions | ✅ جاهز | `.github/workflows/build-exfat.yml` (`workflow_dispatch`، مثل Overdrive) |
| اختبار على جهاز فعلي 14.23 | 🔄 جارٍ — وصلنا لانهيار ثانٍ وتم تجاوزه | انظر قسم «انهيار SIGSEGV» أدناه |

## انهيار SIGSEGV وملف `no-sysime` (مُتحقق على الجهاز 2026-12-26)

بعد حل مشكلة نقل 9021 ظهر انهيار ثانٍ على الجهاز الفعلي:

```
Debug: (signal: 11 (SIGSEGV
thread name: eboot.bin
reason: page fault (user write data, page not present
fault address: 0x000000087b1782c0   RIP: 0x0000000832ce0d40
```

التحليل: الموضع `+0xd40` من مكتبة لوحة مفاتيح النظام `libSceCommonDialog` — الانهيار يحدث مباشرة بعد ربط المكتبة، لأن ربطها مبني على 13.60. في كود العنوان (`title.cpp`، دالة فتح العنوان، `TITLE_SYSIME`) يوجد مفتاح رسمي من المؤلف: إذا وُجد ملف فارغ باسم `no-sysime` في مجلد العنوان (`/app0/no-sysime`)، يتم تخطي تحميل لوحة مفاتيح النظام نهائيًا (`ime_load()` لا تُستدعى)، والمتصفح يستخدم لوحة مفاتيحه الداخلية.

**الحل مُضمّن في البناء**: `tools/build-all.sh` ينشئ الملف تلقائيًا داخل مجلد العنوان قبل بناء الصورة (`touch "$title_dir/no-sysime"`)، فكل بناء قادم من GitHub Actions يحتويه بدون أي خطوة يدوية على الجهاز. وُضع الملف يدويًا أول مرة على الجهاز وتجاوَز الانهيار فعلًا.

**ما تبقّى بعد هذا الحل**: التطبيق يعرض صورة التحميل المتحركة ثم يخرج. هذه هي المشكلة الثانية — قيد التشخيص (أول خطوة: قراءة `browser-title.txt` و`browser-run.txt` بعد التجربة لمعرفة أين توقف هذه المرة).

## لماذا فشل البناء الأول للصورة وكيف حُل

mtools لا يدعم exFAT أصلًا («non DOS media»)، وmount/FUSE غير متاحين في بيئات مقيدة. الحل: كاتب بايثون نقي يكتب قطاع الإقلاع والـFAT والـbitmap وجدول الـupcase والإدخالات مباشرة وفق مواصفة Microsoft. أهم الإصلاحات التي تطلبها ذلك:

- BootChecksum ‏32-bit على 11 قطاعًا (بما فيها قطاع الإقلاع الاحتياطي عند 6)، وقطاعا checksum عند 11 و23، وFAT يبدأ عند 24.
- حقلا Revision ‏(0x0100) وVolumeFlags بصيغتهما الصحيحة.
- جدول upcase: النسخة المضغوطة الموصى بها في المواصفة (5836 بايت، checksum‏ `E619D30D`) — الجداول المؤقتة التي بنيتها يدويًا رفضها fsck.
- إدخالات الملفات بترتيب الحقول الصحيح: timestamps عند 8/12/16، SetChecksum على كامل المجموعة، NameHash، ValidDataLength، وعلم NoFatChain فقط عندما توجد سلسلة.
- DataLength للمجلدات = حجم التخصيص الكلي، وللجداول = حجمها الحقيقي.

## المعمارية النهائية

```
ShadowMount+ ← BrowserPS5.exfat  (جذر الصورة = محتويات PPSA97024)
                   ├─ eboot.bin            (العنوان؛ الرسمي أو المُصلح بالباتش)
                   ├─ browser.elf          (UIProcess، بلا تعديل)
                   ├─ no-sysime            (فارغ؛ يعطّل لوحة مفاتيح النظام على 14.23)
                   ├─ sce_sys/ … fonts/ … audio/ …
                   └─ web-env.txt
/user/homebrew/…   (مرة واحدة عبر FTP: lib/، browserps5-rn/، etc/ssl، fonts، adblock، pdfjs)
                   │
العنوان ──(اتصال 9050)── browser.elf ── WebProcess/NetworkProcess ── WebKit
       └─(file: URI سطر واحد إلى 9021)── elfldr ── يقرأ browser.elf من القرص
```

## خطوات المستخدم على الجهاز (14.23)

1. ابنِ أو نزّل المخرجات: `bash tools/build-all.sh` أو من تبويب Actions.
2. فك `user-homebrew.zip` على الجهاز مرة واحدة (FTP) إلى `/user/homebrew`.
3. انسخ `BrowserPS5.exfat` إلى `USB:/homebrew` أو `/data/homebrew` — ShadowMount+ يعرضه في الشاشة الرئيسية.
4. من الحاسب شغّل `tools/start-via-fileuri.ps1 -Ip <IP>` (أو `.sh`)، ثم افتح «BrowserPS5 RN» من الشاشة الرئيسية.
5. إن لم يعمل: اقرأ `/data/homebrew/PPSA97024/browser-title.txt` و`browser-run.txt`، وأرسل `BrowserPS5-check.elf` الرسمي (112KB) لفحص المنفذ 9021.

## ملفات المستودع

| الملف | الدور |
|---|---|
| `README.md` | التقرير التقني الكامل + تعليمات الاستخدام |
| `STATUS.md` | هذا الملف — ملخص الحالة |
| `tools/exfat_image.py` | كاتب exFAT نقي ببايثون (بدون mount) |
| `tools/extract-release-pack.py` | استخراج الحزمة الداخلية (xz) من `BrowserPS5.elf` الرسمي |
| `tools/build-all.sh` | بناء `BrowserPS5.exfat` + `user-homebrew.zip` من rc17 الرسمي |
| `tools/start-via-fileuri.ps1` / `.sh` | تشغيل فوري عبر `file:` URI بدون تعديل الـeboot |
| `patches/0001-title-file-uri-boot.patch` | إصلاح مصدري نظيف لدالة `start_browser()` |
| `.github/workflows/build-exfat.yml` | بناء تلقائي في GitHub Actions |
| `.gitignore` | يستبعد `dist/` و`stage/` (تُبنى عند الطلب) |

## ما لا يمكن تحقيقه بهذا الطريق

- ps5-react كإطار تشغيل: لا محرك ويب فيه؛ استبدال WebKit به مرفوض.
- exFAT وحده: لا يحمل `/user/homebrew` ولا يحل مشكلة إرسال `browser.elf`.
- ضمان 100% على 14.23: WebKit نفسه لم يُختبر رسميًا على 14.23؛ التجربة الفعلية على الجهاز هي الحكم.
