# حالة المشروع — BrowserPS5 على 14.23

آخر تحديث: 2026-12-30 — إصلاح عجلة USB مدمج تلقائيًا في البناء؛ حزمة exFAT مكتفية ذاتيًا.

## الخلاصة في سطرين

المشكلتان على 14.23: (1) إرسال `browser.elf` (14.9MB) عبر elfldr على 9021 يموت بعد ~130–147KB (BreadJS/elnino#53)، (2) WebKit وعملياته مربوطة بمسارات ثابتة `/user/homebrew`. الحل المنفّذ الآن: باتش ثنائي بنفس الطول يحوّل البادئة إلى `/data/homebrew` في كل الثنائيات، وحمولة إقلاع تلقائية (`payload/boot.c`) تنسخ الـruntime المضمّن داخل الصورة إلى `/data/homebrew` الحقيقي وتطلب `browser.elf` من elfldr بسطر `file:` واحد. صورة exFAT واحدة + `boot.elf` + أمر واحد `start-all.sh` — ولا نسخ يدوي لأي ملف.

## ما تم بناؤه وتجريبه فعليًا

| العنصر | الحالة | الدليل |
|---|---|---|
| كاتب exFAT نقي ببايثون (`tools/exfat_image.py`) | ✅ يعمل بدون mount/root/mtools | صورة حقيقية اجتازت `fsck.exfat -n` كاملًا |
| باتش المسارات بنفس الطول (`tools/patch_runtime_paths.py`) | ✅ منفّذ ومُتحقق محليًا | `/user/homebrew` ← `/data/homebrew` (14 حرفًا) في `eboot.bin` (18)، `browser.elf` (103)، `libWebKitFull` (30)، `WebProcess` (3)، `NetworkProcess` (2)، `fonts.conf` (3) — بدون تغيير الحجم أو بنية SELF/ELF |
| حمولة الإقلاع التلقائي (`payload/boot.c`) | ✅ منفّذة بالـSDK المفتوح | `prospero-clang` من ps5-payload-sdk v0.50؛ تنسخ الـruntime، ترسل `file:` URI، تسجل في `boot-payload.log`؛ حجمها ~100KB تحت حد 14.23 |
| صورة exFAT واحدة مكتفية ذاتيًا | ✅ مبنية ومفحوصة محليًا | جذر الصورة = مجلد العنوان + `runtime/homebrew/…` (كامل الـruntime)؛ `fsck.exfat -n` نظيف |
| ملف `no-sysime` | ✅ مُضمّن في البناء ومُتحقق على الجهاز | يعطّل لوحة مفاتيح النظام التي تنهار على 14.23 |
| خط بناء كامل (`tools/build-all.sh`) | ✅ جاهز | ينزّل rc17 الرسمي، يبني الباتش + الصورة + `boot.elf` |
| إصلاح عجلة ماوس USB | ✅ مدمج في `tools/build-all.sh` | يطبق بعد باتش `start_browser()`، ويتحقق من SHA-256 والبايتات قبل التعديل؛ صورة البناء نجحت محليًا |
| كيبورد USB خارجي | ⚠️ لم يُصلح أو يُثبت | لا يوجد في ZIP باتش كيبورد؛ `no-sysime` يتخطى لوحة مفاتيح النظام فقط، وليس إصلاحًا لإدخال كيبورد USB |
| GitHub Actions | ✅ جاهز | `.github/workflows/build-exfat.yml` (`workflow_dispatch`، مثل Overdrive) |
| اختبار على جهاز فعلي 14.23 | 🔄 يحتاج تجربة الجهاز | الباتش على `eboot.bin` (SELF غير مشفّر، نفس الطول) والنسخ التلقائي لم يُختبرا على الجهاز بعد — انظر «ما يحتاج اختبارًا» |

## كيف تعمل الحزمة على الجهاز (14.23)

```
USB:/homebrew/BrowserPS5.exfat ──ShadowMount+──► /app0/ (العنوان + runtime/homebrew/…)
من الحاسب:  tools/start-all.sh <IP>   ──(boot.elf ~100KB إلى 9021)──► elfldr
الحمولة:  تنسخ /app0/runtime/homebrew/…  ──►  /data/homebrew/…   (مرة واحدة؛ بعدها تحقق حجم فقط)
          ترسل "file:/data/homebrew/browserps5-rn/browser.elf" إلى 127.0.0.1:9021
browser.elf (UIProcess) ── يستمع على 9050 ويفتح العنوان بنفسه
العنوان ──(اتصال 9050)──► UIProcess ── WebProcess/NetworkProcess (من /data/homebrew) ── WebKit
```

لا حاجة إطلاقًا إلى `/user/homebrew`: كل المسارات الثابتة داخل الثنائيات أُعيدت كتابتها إلى `/data/homebrew`، والـruntime يُنسخ تلقائيًا عند أول إقلاع.

## خطوات المستخدم على الجهاز (14.23)

1. انسخ `BrowserPS5.exfat` (من Actions أو البناء المحلي) إلى `USB:/homebrew` أو `/data/homebrew` — ShadowMount+ يعرض «BrowserPS5 RN» في الشاشة الرئيسية.
2. من الحاسب (على نفس الشبكة): `bash tools/start-all.sh <IP-الجهاز>` — الإقلاع الأول ينسخ ~230MB إلى `/data/homebrew` (يظهر إشعار على الشاشة).
3. افتح «BrowserPS5 RN» من الشاشة الرئيسية. المتصفح الحقيقي (WebKit) يظهر.
4. إن لم يعمل: اقرأ `/data/homebrew/browserps5-rn/boot-payload.log` و`/data/homebrew/PPSA97024/browser-title.txt` و`browser-run.txt` وأرسلها.

## ما يحتاج اختبارًا على الجهاز قبل ادعاء النجاح الكامل

- قبول `eboot.bin` المُصلح (SELF بلا إعادة توقيع — الباتش بنفس الطول داخل مقطع القراءة فقط) على 14.23.
- تمرير عجلة ماوس USB فعليًا والتأكد من عدم تحريك تحديد D-pad على الجهاز.
- كيبورد USB: فحص مسار usage إلى `hw_key_input` و`hw_send` ما زال مطلوبًا؛ لا يوجد إصلاح متحقق له.
- نسخ الحمولة من `/app0` (صورة ShadowMount) إلى `/data/homebrew` عبر `kernel_set_proc_rootdir` (نفس تقنية عينة `list_files` في الـSDK).
- تحميل `browser.elf` عبر `file:` URI من elfldr، ثم تشغيل WebKit والعمليات التابعة وفتح موقع خارجي فعليًا.

## انهيار SIGSEGV وملف `no-sysime` (مُتحقق على الجهاز 2026-12-26)

الانهيار عند `libSceCommonDialog+0xd40` بعد ربط لوحة مفاتيح النظام مباشرة. الحل الرسمي من كود المؤلف: ملف فارغ `no-sysime` في مجلد العنوان يتخطى `ime_load()` نهائيًا. مُضمّن تلقائيًا في كل بناء.

## لماذا فشل البناء الأول للصورة وكيف حُل

mtools لا يدعم exFAT أصلًا، وmount/FUSE غير متاحين في بيئات مقيدة. الحل: كاتب بايثون نقي يكتب قطاع الإقلاع والـFAT والـbitmap وجدول الـupcase والإدخالات مباشرة وفق مواصفة Microsoft (BootChecksum، جدول upcase الرسمي `E619D30D`، إدخالات بترتيب الحقول الصحيح). اجتازت الصور `fsck.exfat` كاملًا.

## ملفات المستودع

| الملف | الدور |
|---|---|
| `README.md` | التقرير التقني الكامل + تعليمات الاستخدام |
| `STATUS.md` | هذا الملف — ملخص الحالة |
| `BrowserPS5-14.23.md` | التقرير العربي الكامل للحل |
| `tools/exfat_image.py` | كاتب exFAT نقي ببايثون (بدون mount) |
| `tools/extract-release-pack.py` | استخراج الحزمة الداخلية (xz) من `BrowserPS5.elf` الرسمي |
| `tools/patch_runtime_paths.py` | باتش `/user/homebrew` ← `/data/homebrew` بنفس الطول في الثنائيات |
| `tools/patch_mouse_wheel.py` | باتش محمي لعجلة USB؛ مدمج في البناء بعد إصلاح `start_browser()` |
| `payload/boot.c` | حمولة الإقلاع التلقائي (نسخ الـruntime + طلب `file:`) |
| `tools/build-all.sh` | بناء `BrowserPS5.exfat` + `boot.elf` من rc17 الرسمي |
| `tools/start-all.sh` | إرسال حمولة الإقلاع بأمر واحد من الحاسب |
| `tools/start-all.ps1` | نفس الإرسال من ويندوز (PowerShell، بدون `nc`) |
| `tools/start-via-fileuri.sh` / `.ps1` | الطريقة اليدوية القديمة (بدون حمولة إقلاع) |
| `patches/0001-title-file-uri-boot.patch` | إصلاح مصدري نظيف لدالة `start_browser()` (لمن يعيد بناء العنوان من المصدر) |
| `.github/workflows/build-exfat.yml` | بناء تلقائي في GitHub Actions |

## تشخيص «الحمولة ما ترسل» (مُصلح 2026-12-26)

الحمولة تبدأ الآن بأول سطر: إشعار فوري «BrowserPS5 boot payload started» قبل أي شيء آخر. إن ظهر هذا الإشعار فالحمولة وصلت وحُمّلت وبدأت فعلًا، وأي فشل بعدها يظهر في سجل `boot-payload.log`. إن لم يظهر أبدًا فالمشكلة في الوصول إلى 9021 (IP/elfldr/الشبكة) — سكربت الإرسال يطبع الخطأ الدقيق وعدد البايتات المرسلة. الإرسال نفسه مُختبَر محليًا ضد خادم TCP تجريبي: 99,568 بايت تصل مطابقة بايت-بايت (SHA256 متطابق) عبر `start-all.sh` (Python `sendall`) و`start-all.ps1` (PowerShell `TcpClient`).

## ما لا يمكن تحقيقه بهذا الطريق

- ps5-react كإطار تشغيل: لا محرك ويب فيه؛ استبدال WebKit به مرفوض.
- إعادة بناء `eboot.bin` من المصدر في CI: يتطلب PS5_Vulkan وGPU broker خاصين ببيئة المؤلف غير المتاحة هنا — لذلك الباتش الثنائي بنفس الطول هو الطريق العملي.
- ضمان 100% على 14.23 قبل تجربة الجهاز: WebKit نفسه لم يُختبر رسميًا على 14.23؛ التجربة الفعلية هي الحكم.
