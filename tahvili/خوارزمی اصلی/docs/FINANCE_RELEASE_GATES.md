# گیت پذیرش اصلاح‌های مالی — سرور و اندروید

- بک‌آپ سورس قبل از اولین فیکس: `aef86c60995b0b3db53e4732c06e00c2ddabfeb0` (`source-backup-aef86c6`). PR خط مبنا: #37. این بک‌آپ جایگزین پشتیبان دیتابیس اجرایی نیست.
- هر فیکس جدا: ابتدا سناریوی بازتولید، بعد تست همان سناریو و کل تست‌های سرور هر دو نسخه با دیتابیس موقت مستقل. تست قرارداد Android/API، ساخت Debug و تست JVM جداگانه گزارش شوند. اجرای روی گوشی/امولاتور در برابر سرور آزمایشی را فقط در صورت اجرای واقعی، پاس ثبت کنیم. تا تعیین تکلیف شکست تازه یا گیت اجرا‌نشده، فیکس بعدی شروع نشود.
- workflow `android.yml` برای نسخهٔ اصلی تست JVM/ساخت Debug و برای دیزاین جدید job جداگانهٔ `testDebugUnitTest` دارد. هیچ‌کدام اجرای روی دستگاه یا انتشار اپ نیستند؛ بررسی استاتیک هم جای اجرای روی دستگاه را نمی‌گیرد.

## سناریوهای لازم برای پذیرش مشترک

هر سناریو با همان شناسه‌ها و دادهٔ ساختگی، در هر دو نسخه اجرا شود. اول عدد/وضعیت را از API ثبت کنید؛ بعد در صفحهٔ مربوط همراه با تازه‌سازی، و در سناریوهای منتخب آفلاین و بعد از وصل‌شدن مقایسه کنید. جدول برنامهٔ پذیرش است، نه ادعای اجرای دستی کل برنامه.

| جریان | آزمایش مشترک سرور و اندروید |
| --- | --- |
| ورود و دسترسی | ورود مدیر/منشی/معلم/شاگرد/ولی، انقضا، خروج، تعویض حساب، جداسازی شعبه و عدم نمایش اطلاعات کش‌شده به حساب دیگر |
| ثبت‌نام و کلاس | همان شاگرد در دو کلاس یک معلم و یک کلاس معلم دیگر، عضویت دیرهنگام، انصراف و بازثبت‌نام؛ تطبیق فهرست، پروفایل و وضعیت جلسه |
| حضور دستی و زنده | حاضر/تأخیر/غیبت موجه/غیرموجه، شروع/لغو/پایان، اصلاح جلسه، نرخ ثابت/نفری، یک حضور قطعی جدید و یک هزینهٔ همان جلسه؛ اختلال شبکه و تکرار دکمه |
| مالی و پرداخت | بدهی هر کلاس در برابر مجموع پروفایل؛ دو سهم، کارت‌خوان، پرداخت کامل/ناقص/مازاد، اعتبار مبدأ و مجوز ادمین، پیش‌پرداخت و تکرار درخواست |
| رسید و قسط | تخصیص یک یا چند قسط، رسید، استرداد و ثبت جایگزین؛ تاریخ نامعتبر، خطای میانی، همان کلید با اطلاعات متفاوت، به‌روزرسانی هر دو صفحه |
| تسویهٔ معلم | ثبت جلسه، طلب باز، تسویه، برگشت، تسویهٔ دوباره؛ جمع گزارش، تاریخچه و عدم تغییر حساب شاگرد/وصولی |
| گزارش و آرشیو | دریافت در یک ماه و استرداد در ماه بعد، انصراف با وجه مصرف‌شده/نشده، آرشیو/استرداد/بازیابی، گزارش بدهکاران و کارت‌خوان بدون دوباره‌شماری |
| سایر جریان‌ها | داشبورد، آرشیو افراد، گزارش و خروجی، پیام‌ها/اعلان‌ها، پورتال‌ها، تنظیمات و ناوبری RTL: بازشدن صفحه، خطای سرور، دادهٔ خالی و دادهٔ عادی |

## خط مبنای محلی دیزاین جدید

اجرای کامل قبل از اولین فیکس: **۱۶۰۵ موفق، ۱۲ زیرتست موفق، ۴ شکست**. شناسه‌های مرجع برای مقایسه: `test_class_finance_background_is_owned_by_its_activity_theme`، `test_10a_the_button_text_is_the_one_the_owner_sees`، `test_22b_live_layout_has_start_and_cancel_actions`، `test_android_portal_otp_contract`. این‌ها حذف یا xfail نشده‌اند.

## FIN-09 — تاریخچهٔ وجه کلاس

- قرارداد افزودهٔ `info.collections` در `GET /classes/{id}/full_report`: دریافت، استرداد، خالص، پوشش جلسات و پیش‌پرداخت جدا هستند. `total_revenue` برای کلاینت‌های قبلی همان جمع اعضای فعال است. `months` جریان وجه را به تاریخ سند می‌برد؛ ماه نامعلوم `null` است. این تغییر مخصوص گزارش کلاس است و قرارداد خلاصهٔ مالی سراسری را عوض نمی‌کند.
- مهاجرت افزودهٔ ۹۸ فقط یک ستون nullable برای مبنای جلسه هنگام انصراف عادی اضافه می‌کند. مقادیر تاریخی بازسازی نمی‌شوند؛ پرداخت‌های قدیمی که مبنای قطعی ندارند، در ردیف «بدون تفکیک مطمئن» می‌آیند. گرفتن این مبنا بدهی، کیف یا عملیات تسویه را عوض نمی‌کند.
- معیار پذیرش: کلاس فعال، انصراف با پرداخت مصرف‌شده/مصرف‌نشده/نیمه‌مصرف‌شده، استرداد در ماه بعد، عضویت مجدد، جدایی دو کلاس یک معلم و عدم نسبت‌دادن کیف عمومی به کلاس. مبلغ پیش‌پرداخت این گزارش مجوز انتقال/استرداد خودکار نیست.

## FIN-13، FIN-14، FIN-15 — محافظت از رسید و تلاشِ مجدد

- **FIN-13:** ثبت و تغییر واقعی تاریخِ دریافت از اعتبارسنجی یکسان استفاده می‌کنند. تاریخ ثبت‌شدهٔ قدیمی، اگر تغییر نکند، هنگام اصلاح مبلغ بازنویسی یا ناگهان نامعتبر نمی‌شود.
- **FIN-14:** استرداد جدید با همان لینک رسید، پرداخت ثبت‌نام و پوشش قسط را حتی در آرشیو اصلاح می‌کند، بی‌آنکه خود قسط یا ثبت‌نام را فعال کند. اگر قسط نسبت به تصویر مالی آرشیو تغییر کرد، پیش‌بررسی بازیابی مالی طبق قرارداد قبلی آن تصویر را رد می‌کند؛ بازیابی عملیاتی همچنان ممکن است. استردادهای ثبت‌شده پیش از این فیکس بدون بررسی موردی بازسازی نمی‌شوند.
- **FIN-15:** عملیات کلیددار جدید تاریخِ تقویمی و تعداد جلسه را در درخواست غیرقابل‌تغییر ثبت می‌کند. همان عملیات با مقدار متفاوت ۴۲۲ می‌گیرد و اثر مالی ندارد؛ قالب معادل یک روز همان تاریخ است. کلیدهای قدیمی که این اطلاعات را ثبت نکرده‌اند با قواعد قبلی فقط بازپخش می‌شوند؛ تاریخ اصلی از رسید قابل‌ویرایش حدس زده نمی‌شود.

### FIN-02 / FIN-03 / FIN-05 / FIN-10 (reporting) / FIN-11 / FIN-12

- `payable_balance` is the sum of scoped wallet shares and is shared by the class finance view and invoice. The legacy detail `debt` and invoice `balance_due`/`remaining_tuition` remain contractual. `session_balance_due` and `contract_balance_due` are not additive for historical mixed enrollments: the payable value is the larger of scoped session debt and the reconciled discounted contract balance; any excess contract remainder belongs to the institute side of that same enrollment. Legacy quick-remittance wallet fields are retained. The profile adds `class_debt_total`; its aggregate includes only class dues and the separate eligible legacy wallet residual. A positive credit in another class does not clear a debt, even with the same teacher.
- Debtor rows and statements use scoped balances. The legacy unassigned residual deducts signed class-ledger effects from the wallet debt, excludes archived-only and legacy priced accounts following the old fallback, and never uses that remainder to pay another class. Teacher group counts refer to distinct students per teacher.
- The legacy QR route remains registered; source audit found no current client call in either shipped Android tree. Posted sessions cannot be changed via QR. Eligible attempts get a conflict with direction to the teacher/institute's official correction. No assumption was made about external callers in production.
- Attendance history uses `student_charge` from an active personal ledger charge, not the old general `session_cost`. Before-membership is only inferred from a known registration date in the absence of attendance and contradictory charges. No recalculation or write on reads.
- POS (`pos`) contributes to each wallet and the summary total. Split receipts continue to report the non-refunded wallet; no historical method values were rewritten.
- FIN-10 corrects displayed credit and identifies originating class/teacher and both shares. Admin authorization creates a `ClassCreditTransfer` (no cash receipt, wallet movement, or cash revenue). The original receipt, shares, reason, decision-maker and time are retained; reversal is an audited approval change. The receipt lock serializes approval with refund, deletion and edit. Options are revalidated on submission. See the shipping gates below.
- Android preflight: finance/attendance clarity | native Android, both variants | use existing text/components (design-system, UI/UX), adapt break-ui and clear Persian labels (writing-guidelines) | no motion, web implementation, brand/images, reference extraction or visual handoff | retain RTL and distinguish zero from unknown on older API responses.

### FIN-10 approval UI preflight

Admin selects a scoped receipt and destination, confirms amount and reason, or revokes an earlier approval | existing native finance screen, both Android variants | UI/UX and design-system via existing Material dialogs and spacing; break-ui for long class names/maximum balance; Persian action copy and explicit consequences | no motion, web implementation, branding/images, reference extraction or visual-to-code work | RTL, explicit wallet/receipt/source/destination, stale offers rejected server-side, no silent success, and no cash posting.

- Credit allocation uses the deployed SQLite write lock. A single-wallet positive receipt must identify its original enrollment. A second **active** session-based class of the same student, same teacher and branch can take only the unused share and only up to debt in that share. Ambiguous legacy receipts, installment-linked credits and unverified archived balances are not automatically transferable. An approved transfer prevents edit/refund/deletion of its backing receipt and changing either class's teacher until the allocation is revoked. The grant cannot be recycled as a new cash receipt. Archive snapshots can prove unused origin funds; approvals remain tied to the original enrollment IDs, never to a later re-enrollment.
- Normal withdrawal (not the separate administrative class archive) retains covered Present/Late shares. Full covered fees stay on the original document; partial fees leave the original archived and keep a linked-by-reference covered-only cost document. Uncovered shares follow the existing withdrawal path; absence fees retain the old policy. A full refund or edit that would take the remaining withdrawal coverage below retained cost fails closed. A separate unused receipt can be refunded; partial cash refund of one mixed historical receipt is not implemented. This does not retroactively rewrite older withdrawals.
- No-device validation: RTL labels, selected wallet and exact receipt/amount in confirmation, stale offers handled as errors; Android build and JVM tests are not an instrumented device test. The older redesign checks now resolve visible resources rather than asserting inline labels, verify the actual six-digit guard, and keep the class finance background on the window theme only.
