# اكتشافات 14.23 مع NexHEN — الحل النهائي لمشكلة "يرسل ولا يشتغل"

تاريخ الاكتشاف: 2026-12-28 — جهاز PS5 على فيرموير 14.23، IP: 10.156.83.13

## الخلاصة في سطر واحد

المشكلة مو في الجهاز ولا في NexHEN ولا في kstuff — المشكلة إن `boot.elf` وكل حمولاتنا القديمة انبنت بـSDK قديم (`ps5-payload-sdk` من John Törnblom)، والـcrt تبعه ينهار على 14.23 قبل ما يوصل `main`. الحل: إعادة البناء بنفس الـSDK الحديث اللي بنى NexHEN وelfldr-nxg (`ps-payload-dev/sdk-nxg`).

## الأعراض

- من PS5Upload: أي حمولة من عندنا (hello, diag1/2/3, boot) تقول "تم الإرسال" لكن ما يطلع أي إشعار على الجهاز.
- بالمقابل: NexHEN v1.50 وkstuff-ng-p2k v1.05.2 تُرسل وتشتغل فوراً على نفس الجهاز ونفس المنفذ 9021.
- PS5Upload نفسه يوثق في الـFAQ: *"Sending bytes does not confirm execution"* — "تم الإرسال" معناها انكتبت البايتات في السوكت فقط.

## التحليل العميق — المقارنة مع الحمولات الشغالة

نزّلنا الحمولتين الشغالين من ريليزاتهم الرسمية وقارناهم بملفنا على مستوى الـELF:

| | NexHEN v1.50 (شغال) | kstuff-p2k (شغال) | boot.elf القديم (ما اشتغل) |
|---|---|---|---|
| الدخول `e_entry` | `0x0` | `0x131a40` | `0x60` |
| بايتات الدخول | `_start` صحيح | `_start` صحيح | `__crt_start` مباشرة |
| المكتبات | libkernel_web + LibcInternal + Net | libkernel + SystemService + UserService + LibcInternal + Net | libkernel_web + LibcInternal + Net |

### اكتشاف 1 — الدخول الخاطئ (عطل أول)

قريت كود elfldr-nxg المصدري (`ps-payload-dev/elfldr-nxg`، ملف `source/ps5/elfldr.c`): الـloader يحسب مكان التنفيذ `base_addr + e_entry - min_vaddr` وينط له مباشرة، بدون ما ينادي أي شيء قبله. الـ`_start` الحقيقي في أي حمولة SDK هو أول كود عند العنوان 0: يحفظ الـstack، يظبط محاذاته، ينادي `__crt_start`، ثم يرجع الـstack لمكانه.

حمولاتنا القديمة كانت مبنية بخدعة `-Wl,-e,__crt_start` فصار دخولها `0x60` = `__crt_start` مباشرة، متخطية `_start`. الـcrt مصمم يُنادى من `_start` بعد حفظ الـstack — الدخول المباشر له يخليه ينهار قبل `main` وقبل أول إشعار. هذا وحده يفسر "يرسل ولا يصير شيء" لكل ملفات `payloads-fixed2`.

لكن — حتى بعد إصلاح الدخول لـ`0x0` (بناء بدون الخدعة، تفكيك البايتات متطابق مع NexHEN حرفياً) — النسخة القديمة ما زالت ما اشتغلت. ففي عطل ثانٍ أعمق.

### اكتشاف 2 — الـSDK القديم هو العطل الجذري (السبب الحقيقي)

`boot.elf` الأصلي وكل ملفات diag مبنية بـ`ps5-payload-sdk` القديم. هذا الـSDK يدمج ثوابت `KERNEL_OFFSET_*` وتهيئة crt ثقيلة (`__kernel_init` وغيره) مبنية على كيرنل فيرمويرات قديمة. على 14.23 تنهار هذي التهيئة قبل دخول `main` أصلاً.

الدليل الحاسم — حمولة اختبار واحدة:

- كتبنا `hello.c` صغير جداً: إشعار واحد فقط، بدون `kernel.h`، بدون ملفات، بدون أي اعتماد.
- بنيناها مرتين: مرة بالـSDK القديم، ومرة بـ`sdk-nxg` الحديث (نفس مشروع NexHEN وelfldr-nxg).
- القديمة: ما طلع شيء. **الحديثة: طلع الإشعار على الجهاز فوراً** — المستخدم أكد بنفسه: "والله طلع ضبط".

إذن: الجهاز سليم، الـloader (elfldr-nxg المدمج مع NexHEN) سليم، منفذ 9021 سليم، PS5Upload سليم. العطل الوحيد كان الـtoolchain.

ملاحظة جانبية: قارنا قيم `KERNEL_OFFSET_PROC_P_FD` بين الحديث والقديم وطلعت متطابقة (72) — الفرق مو في القيم، الفرق في الـcrt وطريقة حل الرموز.

## تحديث لاحق (نفس اليوم) — اكتشافان إضافيان على الجهاز

بعد ما اشتغلت الحمولات الحديثة ظهر عطلان ثانيان عند اختبار التطبيق نفسه:

### اكتشاف 3 — `/app0` ما يظهر إلا والتطبيق مفتوح

`boot.elf` كان يفشل فوراً بـ"runtime copy FAILED" إذا انرسل قبل فتح لعبة BrowserPS5 RN، لأن مسار `/app0/runtime/homebrew` داخل صورة الـexFAT ما يُركّب (ShadowMount) إلا أثناء تشغيل التطبيق. الحل: `boot.c` الحين ينتظر حتى 180 ثانية (فحص كل ثانيتين) ويعرض إشعار "waiting... open BrowserPS5 RN now" بدل الفشل الفوري. الترتيب العملي: أرسل `boot.elf` أولاً، وبعدين افتح التطبيق — الحمولة تلقطه أول ما يركّب.

### اكتشاف 4 — باتشر `start_browser` كان وهمياً (سبب خروج التطبيق بعد ثوانٍ)

أهم اكتشاف: `tools/patch_start_browser.py` الأصلي كان **تحققاً فقط** — يطابق الـSHA256 والبايتات، يطبع `INFO`، ويرجع 0، بدون ما يكتب أي تعديل فعلي. و`build-all.sh` أصلاً ما كان يستدعيه. النتيجة: بناء GitHub #8 فيه تطبيق ما زال يرسل `browser.elf` الخام (14.9MB) على 9021 بنفسه، فيموت الإرسال عند ~130KB على 14.23 ويطلع التطبيق بعد شوية — حتى لو اشتغل `boot.elf` قبله، لأن التطبيق ما ينتظر الـUIProcess للأبد.

الباتشر أُعيدت كتابته فعلياً (نفس المواقع الموثقة في الكود الأصلي):

| الموقع | التعديل |
|---|---|
| `0x3263e` (تحميل `send` من GOT) | `jmp rel32` للكهف + NOP×2 (يغطي نفس الـ7 بايتات) |
| كهف int3 عند `0x6e8c4` (44 بايت، بعد `ret`، لا أحد يشير له) | stub من 26 بايت: يعيد تنفيذ `mov r13,[GOT send]` بحساب disp جديد، ثم `lea r14` لعنوان الـURI، `mov ebx,47`، `xor ecx,ecx`، و`jmp` لرأس الـsend loop الأصلي عند `0x32650` |
| خانة صيغة النجاح في `.rodata` (`0x73c1a94`، 53 بايت) | تُكتب فيها سلسلة الـURI (47 بايت) — المرجع الوحيد لها هو `lea rdi` في مسار النجاح، فيطبع الـURI نفسه في اللوغ |
| استدعاء `free` بعد الـloop (`0x32673`) | يُحيّد بـNOP×6 — الـbuffer صار داخل `.rodata` وممنوع ينفك |

نموذج العناوين (مُشتق ومُتحقق من 6 أزواج lea/نص مؤكدة داخل `start_browser`): لملف الـSELF المدمج، `file_off = ELF_vaddr + 0x41a0` للـPT0 والـPT1، وهدف الـlea في فضاء النصوص `B0` يتحول لعنوان ELF حقيقي بـ`ELF_vaddr = B0 + 0x21c50`. الـstub يستخدم `lea` نسبي لنفس هدف الـ`lea` الأصلي عند `0x3267e`، فهو صحيح مهما كان عنوان تحميل الـSELF على الجهاز. الباتشر يتحقق ذاتياً من هذي المطابقة قبل الكتابة، ويرفض التشغيل لو اختلفت.

تحقق نهائي على النسخة التجريبية: 91 بايت مختلف فقط عن الأصل في 4 نطاقات بالضبط (hook، NOPs، stub، URI slot)، والـsend loop الأصلي سليم كما هو.

ومع الباتشر: `boot.c` صار ينسخ `browser.elf` **قبل** الـruntime الكامل (230MB)، فحتى لو فتح المستخدم التطبيق أثناء النسخ، الـfallback حق التطبيق (إرسال الـfile: URI) يلقى الملف جاهزاً. ويعرض إشعار نجاح صريح: `BrowserPS5 APP READY - browser is up, open BrowserPS5 RN now`.

## سلسلة 14.xx — كيف تعمل فعلياً

من توثيق NexHEN الرسمي وريبو ElNino:

- كل فيرموير له offsets وcalibration خاصة به. ElNino يدعم 14.00 و14.10 و14.20 و14.22 و14.23 و14.40 و14.42 بملفات منفصلة لكل واحد.
- NexHEN v1.50 يعلن دعماً كاملاً لـ14.00–14.42. يشغّل `elfldr-nxg` على 9021 (خدمات بصيغة `*-nxg` في `/data/nexHEN/assets/services/`) ويحمل kstuff-ng مدمجاً معه.
- kstuff مخصص (مثل kstuff-ng-p2k v1.05.2) لا يُرسل كحمولة منفصلة فوق NexHEN — يوضع في `/data/nexHEN/assets/services/kstuff.elf` وNexHEN يحمله بدل المدمج. تكديس أكثر من kstuff واحد يسبب تعارض (وفيه تقارير عن إطفاء الجهاز).
- ملاحظة تحقق: ريليز kstuff-ng-p2k v1.05.2 موثق على 13.60 وإصلاحات الأوفسيت فيه مذكورة لحد 14.22 — لكنه شغال فعلياً عند المستخدم على 14.23 ضمن ستاك NexHEN. الأصل الموثق رسمياً لـ14.xx هو الـkstuff المدمج مع NexHEN.

## ما تغيّر في الكود

في `payload/boot.c`:

1. `detect_stack()` — عند بدء التشغيل يكتب في اللوق أي ستاك موجود: NexHEN + kstuff مخصص في مسار `assets/services/kstuff.elf`، أو NexHEN بالـkstuff المدمج، أو etaHEN قديم فقط. ما يلمس أي شيء — تسجيل فقط.
2. `ask_elfldr()` صارت تعيد المحاولة 15 مرة (ثانية بين كل محاولة، مهلة سوكت 3 ثواني): وقت إقلاع NexHEN الـelfldr-nxg يستلم 9021 بدل الـloader القديم، وأول اتصال ممكن ينرفض أثناء التسليم. إعادة المحاولة آمنة لأن elfldr-nxg يشغّل كل حمولة في عملية مستقلة.
3. آلية `file:` بدون تغيير — متحقق منها من README الرسمي لمشروع elfldr-nxg: `echo 'file:/data/payload.elf'` على 9021 يعمل بنفس الطريقة على الـloader القديم والجديد.

## طريقة البناء الصحيحة من الحين فصاعداً

```bash
# الـSDK الحديث (نفس اللي بنى NexHEN)
export PS5_PAYLOAD_SDK=/path/to/sdk5   # تثبيت sdk-nxg لـps5
export PATH=/usr/lib/llvm-20/bin:$PATH

prospero-clang -O2 -Wall -o boot.elf payload/boot.c
# ملاحظة: بدون أي -Wl,-e — الدخول الافتراضي _start عند 0x0 هو الصح
```

تحقق سريع من أي حمولة قبل إرسالها:

```bash
python3 -c "
import struct
d=open('boot.elf','rb').read(64)
print('entry=%#x'%struct.unpack_from('<Q',d,24)[0])  # لازم 0x0
"
```

### اكتشاف 5 — `/app0` ما يظهر لأي حمولة خارجية؛ الحل: استعارة rootdir عملية التطبيق

فحصان أثبتا ذلك على الجهاز (2026-12-28):

- **`diag_app0`**: استطلع `/app0` لمدة 240 ثانية داخل root الـjail الأصلي للحمولة (قبل أي تغيير rootdir) والتطبيق مفتوح طوال الوقت — النتيجة `ENOENT` في كل مرة.
- **`boot.elf` (النسخة القديمة)**: استطلع `/app0/runtime/homebrew` لمدة 180 ثانية داخل الـroot الحقيقي — النتيجة `MISSING` طوال الوقت.
- **`diag_app0b`**: مسح عمليات الـkernel (`kernel_get_proc` + `kernel_get_proc_rootdir`)، واستعار مؤقتاً rootdir كل عملية ذات rootdir غير قياسي، وفحص `/app0/browser.elf` من خلاله. النتيجة: `FOUND title pid=185 ... browser.elf=14933600 bytes, /app0 entries=11` (فيه `browser.elf`, `eboot.bin`, `runtime`, `sce_module`, `no-sysime`, ...).

الاستنتاج: `/app0` (ShadowMount للـexFAT) موجود **فقط** كـrootdir لعملية التطبيق نفسه. `boot.elf` الحالي يستعير الـrootdir هذا للنسخ (browser.elf أولاً ثم شجرة runtime إلى `/data/homebrew`) ثم يستعيد rootdir الحمولة الأصلي قبل طلب `file:` من elfldr. أماناً: القراءة فقط من هياكل proc (نمط SDK `list_files`)، وتغيير rootdir يخص عمليتنا فقط ويُستعاد دائماً.

## طريقة التشغيل على الجهاز (14.23 + NexHEN + kstuff-p2k شغالين)

1. تأكد إن NexHEN محمّل (إشعار NexHEN / الـinstaller على 9090 جاهز).
2. أرسل `boot.elf` (النسخة الحديثة) من PS5Upload إلى 9021 — أو من الطرفية. الحمولة تنتظر فتح التطبيق حتى 3 دقائق (تمسح العمليات دورياً وتستعير rootdir التطبيق للنسخ — اكتشاف 5).
3. افتح لعبة BrowserPS5 RN من الشاشة الرئيسية. الإشعارات المتوقعة بالترتيب:
   - `BrowserPS5 boot payload started`
   - `BrowserPS5: waiting... open BrowserPS5 RN now (boot.elf is waiting for it)` (إذا أرسلت قبل الفتح)
   - `BrowserPS5: preparing runtime (first boot copies ~230 MB)...`
   - `BrowserPS5: browser starting — open BrowserPS5 RN`
   - `BrowserPS5 APP READY - browser is up, open BrowserPS5 RN now`
4. اللوق عند أي توقف: `/data/homebrew/browserps5-rn/boot-payload.log` — ابحث عن سطور `stack:`.
5. ملفات الصورة على الـUSB تُستبدل بنسخة البناء الجديد (`BrowserPS5.exfat` المُرقّعة فعلياً) — نسخة #8 القديمة فيها التطبيق غير المُرقّع.

## مصادر

- NexHEN v1.50: https://github.com/ItsJokerZz/nexHEN/releases/tag/v1.50
- kstuff-ng-p2k: https://github.com/Pharaoh2k/kstuff-ng-p2k/releases
- elfldr-nxg: https://github.com/ps-payload-dev/elfldr-nxg (README + `source/ps5/elfldr.c`)
- sdk-nxg الحديث: https://github.com/ps-payload-dev/sdk-nxg
- PS5Upload: https://github.com/phantomptr/ps5upload (FAQ: "Sending bytes does not confirm execution")
- ElNino (دعم 14.xx بملفات لكل فيرموير): https://github.com/BreadJS/elnino


## مراجعة رسالة `Error reading URI payload` من المصدر (2026-12-28)

راجعت مصدر `ps-payload-dev/elfldr-nxg` بدل استنتاج السبب من نص الخطأ وحده. النتيجة تصحح بعض الفرضيات السابقة:

- **الشرطة `/` لا تُحذف:** في `source/shared/uri.c`, `uri_get_path()` يحدد `begin = uri + i + 1` عند النقطتين في `file:/...`، أي عند الشرطة نفسها. لذلك `file:/data/homebrew/...` يتحول إلى المسار المطلق `/data/homebrew/...`، لا إلى `data/...` نسبي.
- **الـcwd ليس سببًا مرجحًا في هذه النسخة:** خدمة `socksrv` تنفذ `chdir("/")` عند بدء التشغيل. كما أن `bootstrap.c` يرفع rootdir ويزيل jaildir قبل إنشاء الخدمة؛ و`elfldr_spawn_legacy()` يمرر `/` كـcwd. هذا الحكم خاص بمصدر elfldr-nxg الذي تمت مراجعته؛ يجب مطابقة binary الموجود على الجهاز مع هذا المصدر قبل تعميمه.
- **صيغة الطلب وطوله سليمان بحسب `boot.c`:** الطلب الحالي هو `file:/data/homebrew/browserps5-rn/browser.elf\n` بطول 46 بايت شاملًا newline (45 بايت بدونه). قارئ URI يتوقف عند newline، ويقبل أيضًا EOF. لا يوجد دليل في اللوغ أن غياب newline هو السبب.
- **الخطأ المعروض لا يميز السبب:** `on_connection()` يرسل النص نفسه إذا فشل `payload_readuri()` أو إذا فشل `uri_get_content()`. والثاني يشمل فشل فتح الملف أو seek/ftell أو التخصيص أو القراءة/الإغلاق. لذلك اللوغ الحالي لا يثبت أن السبب cwd أو حجم 14.9MB أو صلاحيات الملف.
- **ما نعرفه من سجل الإقلاع:** النسخ إلى المسار المستهدف اكتمل بالعدد المتوقع (14,933,600 بايت) وطلب `file:` أُرسل. هذا يثبت النسخ/الإرسال من منظور `boot.c` فقط، ولا يثبت أن عملية elfldr نفسها استطاعت فتح الملف أو تخصيص buffer له.

### اختبار فاصل عملي من الحاسب

استخدم أداة `tools/probe-fileuri.py` بعد بناء/إتاحة النسخة المحلية. ابدأ بملف السجل الموجود على الجهاز، وهو ملف نصي وليس ELF:

```bash
python3 tools/probe-fileuri.py <IP-PS5> /data/homebrew/browserps5-rn/boot-payload.log
```

إذا أعاد loader `Error spawning payload` فهذا **نجاح تشخيصي**: URI فُكّ والملف قُرئ، ثم رُفض فقط لأنه ليس ELF. أما `Error reading URI payload` في هذا الاختبار فيعني أن الملف لم يُقرأ من منظور خدمة loader (أو أن طلب URI نفسه لم يُحلل)، فنركز على نسخة loader/rootdir/المسار قبل حجم الملف.

ثم اختبر الملف الفعلي:

```bash
python3 tools/probe-fileuri.py <IP-PS5> /data/homebrew/browserps5-rn/browser.elf
```

قارن الردين واحفظ المخرجات. إذا نجح اختبار السجل برسالة `Error spawning payload` بينما اختبار `browser.elf` يعيد `Error reading URI payload`، فقد عزلنا المشكلة إلى قراءة الملف الكبير أو تخصيص/قراءة محتواه، وليس إلى حذف الشرطة أو cwd. وإذا لم يظهر رد نصي، افحص `browser-title.txt` و`boot-payload.log` لأن التحميل قد يكون قُبل أو أُغلق الاتصال بعد بدء العملية.

الأداة لا تعدل الجهاز ولا تحمّل ملفًا جديدًا؛ إنها تطلب من loader قراءة المسار المحدد، لذا ابدأ بملف السجل غير التنفيذي. لا أعتبر السبب الجذري محسومًا إلى أن تتوفر نتيجة الاختبارين أو errno من سجل خدمة elfldr المطابقة للنسخة العاملة على الجهاز.


### قراءة الحزمة التي أرسلها المستخدم (`ترتيب.zip`)

تمت مراجعة كل ملفات ZIP. في كلا المجلدين 1 و2، يثبت `boot-payload.log` أن `boot.elf` بدأ، وجد عملية العنوان، نسخ `browser.elf` بالحجم المتوقع (`14,933,600` بايت)، أتم نسخ الـruntime، ثم أرسل طلب `file:`. وفي `2/browser-run.txt` يظهر صراحةً `[elfldr.elf] Error reading URI payload`؛ ويؤكده `2/browser-title.txt` برسالة طولها 41 بايت. لذلك الفشل قبل بدء UIProcess، وليس عطل WebKit أو GPU. المجلد 1 لا يحتوي رد loader نصيًا، لكنه أيضًا ينتهي بفشل UIProcess خلال 60 ثانية.

لا تحتوي هذه السجلات على errno الداخلي الذي يفصل بين تحليل URI وفشل `fopen`/القراءة/التخصيص. أُضيف إلى `boot.c` فحص مستقل قبل طلب `browser.elf`: يطلب من elfldr قراءة `boot-payload.log` (ملف نصي غير قابل للتنفيذ كـELF)، ويسجل النتيجة في سجل الإقلاع. ظهور `file probe PASS` يعني أن المسار والقراءة الأساسية يعملان، وعندها ينحصر الاشتباه في قراءة/تخصيص ملف `browser.elf` الكبير؛ أما `file probe FAIL` فيوجهنا إلى مسار الملف أو namespace/نسخة loader. لا يحتاج المستخدم إلى إعادة إرسال الملفات الموجودة؛ يكفي سجل `boot-payload.log` من تشغيل النسخة التشخيصية الجديدة.
