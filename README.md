# BrowserPS5 على 14.23: هل ينفع ps5-react وطريقة بناء Overdrive؟

## الجواب المباشر

لا يصلح ps5-react لتشغيل BrowserPS5. هو إطار واجهات يكتب React/JSX ويعرضها على شاشة PS5 مباشرة، ولا يحتوي محرك HTML أو CSS أو JavaScript للصفحات ولا WebKit إطلاقًا. تطبيق مبني عليه سيكون واجهة مثل Overdrive، لا متصفحًا.

الذي ينفع من Overdrive هو طريقة التغليف والتثبيت فقط: مجلد التطبيق يوضع داخل صورة exFAT (كتل 64 كيلوبايت) يكون جذرها محتويات المجلد، فيلتقطها ShadowMount+ ويعرض عنوانها في الشاشة الرئيسية، والصورة تُبنى في GitHub Actions.

بهذه الطريقة يمكن إنتاج `BrowserPS5.exfat`، لكن الصورة وحدها لا تكفي: BrowserPS5 يحتاج ملفات تشغيل في `/user/homebrew` (حجمها يقارب 400 ميغابايت) لا يحملها الـexFAT، ويحتاج عند كل فتح إلى إرسال `browser.elf` (14.9 ميغابايت) إلى elfldr على المنفذ 9021. على 14.23 هذا الإرسال هو نقطة الفشل المرجحة، وهي سبب توقف التطبيق بعد شاشة التحميل. الإصلاح العملي: إبقاء WebKit كما هو، وتغيير سطر الإقلاع ليطلب من elfldr تحميل `browser.elf` من مساره برسالة `file:` قصيرة بدل إرسال الملف كاملًا، وتغليف مجلد العنوان كـexFAT على طريقة Overdrive.

هذا المستودع يحتوي التطبيق العملي كاملًا: سكربتات البناء والتغليف والتشغيل، وباتش مصدري نظيف لإصلاح الإقلاع في `title.cpp`، وبقية هذا الملف هي التقرير التقني نفسه.

---

## طريقة الاستخدام على 14.23

### ما تحتاجه على الجهاز

- PS5 على فيرموير 14.23 مع ElNino (أو أي elfldr على المنفذ 9021 يدعم `file:` URI).
- kstuff + ShadowMountPlus.
- شبكة محلية: الحاسب والجهاز على نفس الشبكة.

### الخطوة 1: ثبّت `/user/homebrew` مرة واحدة

المتصفح يحتاج ملفات تشغيل مشتركة (المكتبات، الخطوط، شهادات SSL، adblock، pdfjs) في `/user/homebrew`. هذه لا تأتي داخل صورة الـexFAT لأن ShadowMount+ يركّب مجلد العنوان فقط.

ابنِ الحزمة أو نزّلها من مخرجات الـworkflow:

```bash
bash tools/build-all.sh
```

ينتج:

- `dist/BrowserPS5.exfat` — صورة العنوان (جذرها محتويات مجلد `PPSA97024`).
- `dist/user-homebrew.zip` — فك ضغطه على الجهاز بحيث يصبح `/user/homebrew/...`.

انسخ `user-homebrew.zip` عبر FTP وفك ضغطه مرة واحدة، وانسخ `BrowserPS5.exfat` إلى `USB:/homebrew` أو `/data/homebrew` — ShadowMount+ سيركّبه ويظهر العنوان في الشاشة الرئيسية.

### الخطوة 2: شغّل المتصفح (بدون تعديل أي ملف رسمي)

على 14.23 إرسال `browser.elf` (14.9MB) عبر elfldr يفشل بعد ~130–147KB (BreadJS/elnino#53)، وهذا سبب خروج التطبيق بعد شاشة التحميل. الحل: أرسل سطرًا نصيًا واحدًا يطلب من elfldr تحميل الملف من القرص بنفسه:

ويندوز (PowerShell):

```powershell
.\tools\start-via-fileuri.ps1 -Ip 192.168.1.50
```

لينكس/ماك:

```bash
bash tools/start-via-fileuri.sh 192.168.1.50
```

`browser.elf` يستمع على 9050 ثم يفتح العنوان بنفسه (`launch_title`)، والعنوان عند فتحه يتصل بـ9050 مباشرة ولا يحتاج إرسال شيء. بعد تشغيل السكربت افتح «BrowserPS5 RN» من الشاشة الرئيسية.

### الخطوة 3: تحقق من السبب إن لم يعمل

- أرسل `BrowserPS5-check.elf` الرسمي (112KB، أصغر بكثير من حد الفشل) إلى 9021 بأداة الإرسال المعتادة، ثم اقرأ `/data/homebrew/PPSA97024/BrowserPS5-check.txt`.
- افتح `/data/homebrew/PPSA97024/browser-title.txt` — إن وجدت `FAIL sending /app0/browser.elf to elfldr: N of M bytes` فالمشكلة في النقل مؤكدة، والحل هو الخطوة 2 أو الباتش أدناه.
- سجل المتصفح في `/app0/browser-run.txt` (داخل مجلد العنوان).

### الإصلاح الدائم (باتش مصدري)

الملف `patches/0001-title-file-uri-boot.patch` يعدّل دالة `start_browser()` في `poc/browser/title/title.cpp` من مستودع BrowserPS5 الأصلي: بدل قراءة `browser.elf` وإرساله عبر السوكت، ينسخ العنوان الملف محليًا إلى `/data/homebrew/browserps5-rn/browser.elf` ثم يرسل `file:/data/homebrew/browserps5-rn/browser.elf` سطرًا واحدًا. لا يتغير أي شيء آخر في WebKit أو العنوان. يُطبَّق عند إعادة بناء العنوان من المصدر الأصلي:

```bash
cd BrowserPS5/poc/browser/title   # نسخة من المستودع الأصلي
patch -p1 < ../../patches/0001-title-file-uri-boot.patch
bash build.sh                      # بنفس طريقة المستودع الأصلي
```

### ملفات هذا المستودع

| الملف | الدور |
|---|---|
| `STATUS.md` | ملخص حالة المشروع وما تم بناؤه وتجريبه |
| `tools/build-all.sh` | ينزّل rc17 الرسمي، يستخرج الحزمة الداخلية، يبني `BrowserPS5.exfat` و`user-homebrew.zip` |
| `tools/exfat_image.py` | كاتب exFAT نقي ببايثون: يكتب الصورة كاملة (64K clusters) بدون mount أو root، على طريقة Overdrive، ومُتحقق منه بـfsck.exfat |
| `tools/extract-release-pack.py` | يستخرج الأرشيف المضغوط (xz) من داخل `BrowserPS5.elf` الرسمي (338 ملفًا) |
| `tools/start-via-fileuri.ps1` / `.sh` | تشغيل `browser.elf` عبر `file:` URI بدون تعديل الـeboot |
| `patches/0001-title-file-uri-boot.patch` | إصلاح مصدري نظيف لدالة `start_browser()` |
| `.github/workflows/build-exfat.yml` | بناء تلقائي في GitHub Actions (`workflow_dispatch`) على طريقة Overdrive |

---

## 1. ما الذي يفعله ps5-react فعلًا

ps5-react (half144/ps5-react، رخصة GPL-3.0) إطار لتطبيقات PS5 بواجهة React. حسب README: التطبيق يعمل في مضيف أصلي خاص به، «without a browser or Sony RNPS hooks» [2]. سلسلة العرض:

- كود React/JSX يُحزَّم بـ esbuild ثم يشغله QuickJS (طبقة Embedded React).
- الشجرة الناتجة ترسم في ذاكرة إطار (software renderer) بصيغة ARGB.
- OpenGL presenter يعرض الإطار على الشاشة.

ما يوفره للإطار: عناصر واجهة، أحداث لمس/أزرار، صور، و`Http.request` يجلب نصًا أو JSON من الشبكة (مع خيار قراءة منفصلة للنص والصور). لا يوجد محرك تخطيط HTML/CSS، ولا DOM، ولا محرك JavaScript للصفحات، ولا WebKit. لذلك لا يمكن لـps5-react أن يفتح Google ولا أي موقع: أقصى ما يستطيعه هو واجهة تعرض بيانات جلبها بنفسه.

نقطة أخرى مهمة: ps5-react لا يتصل بالشبكة أو نظام الملفات بنفسه. حسب README و`docs/NETWORKING.md` و`docs/STORAGE.md`، يحتاج التطبيق إلى «resident Lapy or an ELF loader on localhost port 9021»، وأداة `lapy.elf` (ملف ELF صغير) تُرسل إلى elfldr عبر المنفذ 9021 لرفع الصلاحيات [2][3]. هذا يعني أن أي تطبيق ps5-react ناجح على 14.23 يعتمد على elfldr، لكن على ملف صغير فقط.

---

## 2. كيف بُني Overdrive وكيف يُثبَّت

Overdrive مستودع MyLuxy/overdrive [1]، وهو تطبيق ps5-react كامل:

| العنصر | القيمة |
|---|---|
| المعرّف | `PPSA99058` |
| Content ID | `UP9000-PPSA99058_00-OVERDRIVE0000000` |
| الإصدار | `01.010.000` |
| الدقة/التحديث | 1920×1080، 60 هرتز |
| الشبكة | `networking: true` |
| نظام الملفات | `filesystemAccess: "console"` |
| المهلة | `timeoutSeconds: 0` |

هذه القيم من `app/app.json` [4].

**خط البناء:**

1. `npm run build` يشغّل `packaging/build.sh`، الذي يستدعي `ps5-react/tools/build_ps5.py`.
2. الناتج مجلد `dist/PPSA99058` (هو مجلد التطبيق: `eboot.bin` و`sce_module` و`sce_sys` و`data`)، مع ملف `.zip` و`.receipt.json`، ويتحقق منه `tools/verify.py` [2].
3. `packaging/make-exfat.sh` يصنع الصورة: كتل 64 كيلوبايت، تسمية `OVERDRIVE`، جذر الصورة = محتويات مجلد التطبيق نفسه (`/eboot.bin`، `/sce_module/`، `/sce_sys/`، `/data/…`)، ثم يركّب الصورة وينسخ الملفات ويفحصها بـ`fsck.exfat`. يوجد أيضًا `make-exfat-mac.sh` لماك [1].
4. `.github/workflows/build.yml` يشغّل الخط على `ubuntu-24.04` مع clang 18 وأدوات exFAT، ويُشغَّل يدويًا فقط (`workflow_dispatch`؛ الدفع إلى المستودع لا يبني)، وينتج `Overdrive.exfat` و`update.zip`، وينشئ إصدارًا من نوع draft باسم `v<version>` [1].

**التثبيت:** يُنسخ `Overdrive.exfat` إلى `USB:/homebrew` أو إلى `/data/homebrew` عبر FTP، ثم يلتقطه ShadowMount+ (يحتاج kstuff + ShadowMount+) ويركّبه ويعرض أيقونته في الشاشة الرئيسية. README يقول إن Overdrive مُختبر على 13.60 مع kstuff وShadowMount [1].

---

## 3. كيف يعمل BrowserPS5 وما يحتاجه

BrowserPS5 من ramalhoboss/BrowserPS5 [5]، عنوان PS5 أصلي (`PPSA97024`) بمحرك WebKit (WebKit 627.1.7، 49 ملف ترقيع و77 تعديلًا في المصدر)، مع 35 مكتبة تقريبًا (Mesa، GStreamer، FFmpeg، Cairo، HarfBuzz، ICU، curl، OpenSSL، SQLite، ANGLE). يعمل بثلاثة أجزاء تتخاطب عبر TCP وذاكرة مشتركة:

| الملف | الحجم | الدور |
|---|---|---|
| `eboot.bin` (SELF) | 195,892,732 | العنوان؛ فيه WebProcess ومحرك JIT |
| `browser.elf` | 14,933,600 | UIProcess: يستمع على 9050 ثم يفتح العنوان |
| `libWebKitFull.so.SOVERSION` | 165,555,336 | WebKit |
| `libEGL.so.1` | 22,278,392 | EGL |
| `libvulkan.so.1` | 26,142,200 | Vulkan |
| `WebProcess.elf` و`NetworkProcess.elf` | 90,464 لكل منهما | عمليات الويب والشبكة |
| `BrowserPS5.elf` (المثبّت) | 115,956,736 | أرشيف xz فيه 338 ملفًا |

استخرجت حزمة `BrowserPS5-1.0.0-rc17.zip` الرسمية وفحصت محتواها: 338 ملفًا بحجم إجمالي 473 ميغابايت، موزعة على مجلدين: `/data/homebrew/PPSA97024` (العنوان و`browser.elf` و`sce_sys` والخطوط والصوت وشاشة البداية و`web-env.txt`) و`/user/homebrew` (المكتبات والعمليات و`etc/ssl` و`etc/fonts` و`share/fonts` وadblock وpdfjs).

**سلسلة الإقلاع حسب `poc/browser/title/title.cpp` و`remote.c`:**

1. العنوان يتصل بـ`127.0.0.1:9050` (منفذ UIProcess). إن لم يجد أحدًا، يقرأ `/app0/browser.elf` ويرسله خامًا إلى `127.0.0.1:9021` (elfldr).
2. ينتظر حتى 60 ثانية (`CONNECT_SECONDS`) اتصال UIProcess على 9050.
3. عند النجاح: `browser.elf` فتح الذاكرة المشتركة `bps5view`، استمع على 9050، ثم نادى `launch_title()` لفتح العنوان، ثم `accept`.
4. عند الفشل: يظهر شاشة تحميل ثم يُغلق، ويكتب السبب في `/app0/browser-title.txt` وسجل المتصفح في `/app0/browser-run.txt`. (عند التثبيت كمجلد في `/data/homebrew/PPSA97024`، يكون `/app0` هو هذا المجلد.)

رسائل الفشل الحرفية في `title.cpp`: `FAIL elfldr does not answer on 127.0.0.1:9021`، `FAIL sending /app0/browser.elf to elfldr: N of M bytes`، `FAIL the UIProcess did not answer on 127.0.0.1:9050 in N s`.

**التثبيت الرسمي:** `BrowserPS5.elf` (110 ميغابايت) يُرسل عبر elfldr إلى 9021 فيفك الأرشيف ويكتب 338 ملفًا. README يشترط elfldr على 9021 وShadowMount+ في كل فتح، ويقول إن التطبيق مُختبر على 13.60 فقط (وتقارير المستخدمين: 11.20 يعمل، 12.20 لا يقلع) [5][6].

---

## 4. مقارنة بيئة التشغيل

| | Overdrive | BrowserPS5 |
|---|---|---|
| الإطار | ps5-react (React → QuickJS → رسم برمجي → OpenGL) | WebKit 627.1.7 أصلي |
| المحرك | لا يوجد محرك ويب | WebKit كامل |
| العمليات | عملية واحدة | العنوان + UIProcess + WebProcess + NetworkProcess |
| ملفات التشغيل | كلها داخل صورة exFAT | العنوان في `/data/homebrew/PPSA97024`، والباقي في `/user/homebrew` |
| طريقة التثبيت | `Overdrive.exfat` يلتقطه ShadowMount+ | `BrowserPS5.elf` (110MB) عبر elfldr، أو مجلد يدوي |
| عند كل فتح | لا يحتاج شيئًا | يحتاج elfldr على 9021 ليرسل `browser.elf` |
| الشبكة | عبر helper صغير (Lapy) يُرسل إلى 9021 | عبر NetworkProcess + WebKit |
| الرفع (elevation) | `lapy.elf` صغير | لا يوجد؛ يعتمد على elfldr نفسه |
| الفيرموير المُختبر | 13.60 (والمستخدم يؤكد عمله على 14.23) | 13.60 فقط |
| الاعتماديات | kstuff + ShadowMount+ | kstuff + ShadowMount+ + elfldr في كل مرة |

---

## 5. لماذا يعمل Overdrive على 14.23 ويتوقف BrowserPS5 بعد شاشة التحميل

**Overdrive لا يلمس WebKit.** كل ما يحتاجه من النظام: عنوان يُركَّب من exFAT، وعملية واحدة ترسم، وhelper صغير يُرسل إلى elfldr. النجاح هنا يعني أن elfldr على 9021 يعمل، وأن ShadowMount+ يركّب الصورة، وأن العنوان يقلع. لا يعني أبدًا أن WebKit متوافق مع 14.23.

**BrowserPS5 يفشل قبل WebKit.** نقطة الفشل المرجحة هي إرسال `browser.elf` (14.9MB) عبر 9021. الدليل:

- `elfldr` (ps5-payload-dev) يستقبل اتصالًا واحدًا في كل مرة، ويقرأ الترويسة ثم يستقبل بقية الحجم بـ`MSG_WAITALL` [11]. إرسال ملف 14.9MB يحتاج نقلًا مستقرًا عبر عشرات الثواني.
- ElNino، وهو حل 14.00–14.42 (و14.23 مدعوم) [13]، يرفق `elfldr.elf` بحجم 394,480 بايت، ويدعم `file:` URIs (رسالة نصية قصيرة تجعل elfldr يقرأ الملف من القرص بنفسه) [14].
- في ElNino issue #53 (مفتوحة، Backlog): على 14.23 يفشل نقل KSTUFF (2.07MB) بعد 147,028 أو 130,696 بايت برسالة `Connection reset by peer`؛ وعلى 14.42 تفشل كل عمليات النقل؛ وحتى HTTP URI يفشل [12]. أي أن المنفذ 9021 على 14.23 يتحمل نقل ملفات صغيرة فقط.
- مثبّت BrowserPS5 حجمه 110 ميغابايت، أي أكبر 50 مرة من الحد الذي فشل عنده KSTUFF. لهذا «لا يتعرف ولا يتثبت» كـELF.
- لا يوجد بديل: etaHEN آخر إصداره 2.5B ولا يذكر دعم 14.x، وOnionHEN (المبني عليه) يعلن 4.03–13.60 فقط [17][18]، وkstuff-ng v1.05 يعلن 1.00–13.60 [15]. دعم 14.23 يأتي من ElNino ونسخ kstuff-ng المجتمعية وShadowMountPlus 1.7beta14a [16].

**النتيجة:** التطبيق يُثبَّت كمجلد ويعمل جزءًا من الثانية ثم يخرج، لأن العنوان لا يجد UIProcess على 9050 ولا يستطيع إرسال `browser.elf` إلى elfldr. WebKit لم يبدأ أصلًا، لذلك لا يوجد دليل على أنه لا يعمل على 14.23. السبب في `browser-title.txt` سيقول أيًا من الرسائل الثلاث أعلاه.

---

## 6. ما الذي يُؤخذ من Overdrive وما الذي يجب أن يبقى من BrowserPS5

**يُؤخذ من Overdrive:**

- فكرة الصورة: exFAT بكتل 64 كيلوبايت، جذرها محتويات مجلد العنوان.
- سكربت `make-exfat.sh` (أو ما يقابله) لبناء الصورة.
- خط GitHub Actions: `ubuntu-24.04` + `workflow_dispatch` + رفع الصورة كـartifact/إصدار.
- خطوة التثبيت عبر ShadowMount+.

**يبقى من BrowserPS5 كما هو:**

- `eboot.bin` و`browser.elf` و`libWebKitFull.so.SOVERSION` و`libEGL` و`libvulkan` و`WebProcess.elf` و`NetworkProcess.elf` وكل المكتبات والخطوط وSSL.
- WebKit نفسه بلا أي تعديل.
- ملفات `/user/homebrew`.

**يُعدَّل في BrowserPS5 (تعديل صغير جدًا):**

- سطر الإقلاع في `title.cpp` (دالة `start_browser`) ليطلب من elfldr تحميل `browser.elf` من مساره بدل إرساله.

---

## 7. المعمارية المقترحة: BrowserPS5.exfat على 14.23

```
ShadowMount+ ← BrowserPS5.exfat  (جذر الصورة = محتويات PPSA97024)
                   ├─ eboot.bin            (العنوان، معدّل: start_browser يرسل "file:…")
                   ├─ browser.elf          (UIProcess، 14.9MB، بلا تعديل)
                   ├─ sce_sys/ … fonts/ … audio/ …
                   └─ web-env.txt
/user/homebrew/…   (تُنسخ مرة واحدة: lib/، browserps5-rn/، etc/ssl، etc/fonts، share/fonts، adblock، pdfjs)
                   │
العنوان ──(اتصال 9050)── browser.elf ── WebProcess/NetworkProcess ── WebKit
       └─(رسالة file: قصيرة إلى 9021)── elfldr ── يقرأ browser.elf من القرص ويشغّله
```

### 7.1 الصورة

- تُبنى في GitHub Actions من حزمة rc17 الرسمية: يفك الأرشيف، يُجهّز مجلد `PPSA97024`، يكتب `[Boot]` و`param.sfo` و`sce_sys` كما في الحزمة، ثم يصنع `BrowserPS5.exfat` بكتل 64 كيلوبايت.
- تُنسخ إلى `USB:/homebrew` أو `/data/homebrew`.
- ملاحظة: ShadowMount+ يطلب أن تكون ملفات اللعبة في جذر الصورة؛ هذا محقق لأن جذر الصورة هو محتوى مجلد العنوان نفسه.

### 7.2 ملفات `/user/homebrew`

الصورة لا تحملها لأن ShadowMount+ يركّب مجلد العنوان فقط. الحل العملي: تُنسخ مرة واحدة عبر FTP (أو بسكربت) إلى `/user/homebrew`، وتبقى بعد ذلك. حجمها يقارب 400 ميغابايت (المكتبات والخطوط وSSL وadblock وpdfjs).

### 7.3 إصلاح الإقلاع (تعديل واحد)

في `title.cpp` دالة `start_browser`، بعد الاتصال بـ`127.0.0.1:9021`، بدل قراءة `/app0/browser.elf` وإرساله، تُرسل سطرًا واحدًا:

```
file:/data/homebrew/PPSA97024/browser.elf\n
```

ثم تُغلق الاتصال. elfldr يقرأ الملف من القرص محليًا ويشغّله، والعنوان ينتظر على 9050 كما هو. لا حاجة لأي تغيير في `browser.elf` ولا في WebKit.

نقطة يجب الانتباه لها: العنوان يرى نفسه في `/app0`، لكن elfldr (وهو payload) يرى نظام الملفات الحقيقي، لذلك المسار في الرسالة يجب أن يكون المسار الحقيقي `/data/homebrew/PPSA97024/browser.elf` لا `/app0/…`.

وإن ثُبّت العنوان من صورة exFAT فمساره الحقيقي قد يختلف (حسب مكان تركيب ShadowMount+). الحل: ينسخ العنوان `browser.elf` من `/app0` إلى مسار معروف (مثل `/data/homebrew/browserps5-rn/browser.elf`) ثم يرسل `file:` لذلك المسار. النسخ المحلي لا يمر بالشبكة، فلا يتأثر بمشكلة 9021.

### 7.4 بديل فوري بدون أي تعديل

`browser.elf` يستمع على 9050 ثم ينادي `launch_title()`، والعنوان أول ما يبدأ يحاول الاتصال بـ9050 قبل أن يرسل شيئًا. لذلك يمكن:

1. إرسال `file:/data/homebrew/PPSA97024/browser.elf` إلى 9021 من الحاسب (سطر قصير).
2. فتح التطبيق من الشاشة الرئيسية؛ سيجد UIProcess على 9050 ويتصل به مباشرة.

هذا يختبر الفرضية كلها دون تعديل أي ملف.

---

## 8. خطوات التحقق العملية

1. **فحص البيئة:** أرسل `BrowserPS5-check.elf` (112 كيلوبايت، أصغر بكثير من حد الفشل) عبر أداة `send.ps1` أو أي أداة إرسال إلى 9021، ثم اقرأ `/data/homebrew/PPSA97024/BrowserPS5-check.txt`. الملف يذكر هل elfldr يستجيب على 9021، وهل الملفات موجودة.
2. **قراءة سبب التوقف:** افتح `/data/homebrew/PPSA97024/browser-title.txt` وابحث عن إحدى الرسائل الثلاث. إن كانت `FAIL sending /app0/browser.elf to elfldr: N of M bytes` فالمشكلة في النقل مؤكدة.
3. **اختبار `file:` بدون تعديل:** من حاسب على نفس الشبكة:

   ```bash
   printf 'file:/data/homebrew/PPSA97024/browser.elf\n' | nc <IP_PS5> 9021
   ```

   أو من PowerShell على ويندوز:

   ```powershell
   $c = [System.Net.Sockets.TcpClient]::new("<IP_PS5>", 9021)
   $s = $c.GetStream()
   $b = [Text.Encoding]::ASCII.GetBytes("file:/data/homebrew/PPSA97024/browser.elf`n")
   $s.Write($b, 0, $b.Length)
   [IO.StreamReader]::new($s).ReadToEnd()
   ```

   إن ظهرت مخرجات elfldr أن التطبيق يعمل، ثم فتحت التطبيق من الشاشة الرئيسية وظهر المتصفح، فالفرضية صحيحة والخطوة التالية هي تعديل `start_browser` وتغليف الصورة.

---

## 9. ما لا يمكن تحقيقه بهذا الطريق

- **ps5-react كإطار تشغيل:** لا محرك ويب فيه؛ استبدال WebKit به يعني متصفحًا مزيفًا بواجهة React، وهذا مرفوض.
- **exFAT وحده:** لا يحمل `/user/homebrew` ولا يحل مشكلة إرسال `browser.elf`.
- **نسخ Overdrive حرفيًا:** Overdrive تطبيق مختلف تمامًا؛ المشترك هو التغليف فقط.
- **دعم 14.23 الرسمي:** BrowserPS5 لا يعلن 14.23؛ هذا عمل تجريبي يعتمد على ElNino وShadowMount+.

---

## المراجع

1. Overdrive — https://github.com/MyLuxy/overdrive (و`app/app.json`، `.github/workflows/build.yml`، `packaging/make-exfat.sh`)
2. ps5-react — https://github.com/half144/ps5-react (README، `docs/STORAGE.md`، `docs/NETWORKING.md`، `docs/HARDWARE.md`، `native/ps5/payload_loader.cpp`)
3. ps5-react `tools/build_ps5.py`
4. Overdrive `app/app.json`
5. BrowserPS5 — https://github.com/ramalhoboss/BrowserPS5 (README، CHANGELOG)
6. BrowserPS5 `poc/browser/title/title.cpp` و`remote.c` و`poc/release-rn/install.c` و`check.c`
7. إصدار BrowserPS5 v1.0.0-rc17 — https://github.com/ramalhoboss/BrowserPS5/releases/tag/v1.0.0-rc17
8. ShadowMountPlus — https://github.com/drakmor/ShadowMountPlus
9. kstuff-ng — https://github.com/EchoStretch/kstuff-ng
10. نسخ kstuff-ng لـ14.23: https://github.com/Fenix46/kstuff-ng-14.23
11. elfldr — https://github.com/ps5-payload-dev/elfldr (`socksrv.c`، `uri.c`)
12. ElNino issue #53 — https://github.com/BreadJS/elnino/issues/53
13. ElNino — https://github.com/BreadJS/elnino
14. ElNino `elfldr.elf` (394,480 بايت، يدعم `file:/`)
15. kstuff-ng v1.05 (1.00–13.60)
16. ShadowMountPlus 1.7beta14a (offsets لـ14.x)
17. etaHEN — https://github.com/etaHEN/etaHEN (2.5B)
18. OnionHEN — https://github.com/aydencharles/onionHEN (4.03–13.60)
19. مستودع المستخدم — https://github.com/kaledjohani09-netizen/BrowserPS5-14.23jp

---

## كيف جُمعت البيانات

- قراءة مستودعي Overdrive وps5-react وBrowserPS5 وelfldr والوثائق المرفقة بها.
- تنزيل حزمة rc17 الرسمية (115,947,562 بايت) واستخراج الأرشيف الداخلي (338 ملفًا، 473 ميغابايت) وقياس أحجام الملفات.
- فحص `title.cpp` و`remote.c` و`check.c` و`install.c` لاستخراج المسارات والمنافذ والرسائل.
- مقارنة بصمات `elfldr.elf` المرفق مع ElNino مع الإصدارات الرسمية، وقراءة شيفرة `uri.c` و`socksrv.c`.
- مراجعة حالة 14.23: ElNino، kstuff-ng، ShadowMountPlus، etaHEN، OnionHEN، وتقرير issue #53.
