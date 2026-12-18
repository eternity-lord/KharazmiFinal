# راهنمای آزمایش ارتقای دیتابیس قدیمی روی Windows

> **این راهنما برای دیتابیس ساختگیِ نسخهٔ قدیمی است.** مشاهده‌های ثبت‌شده با commit `ba44013` روی Windows و Python 3.10: اجرای اول DB تازه، 93 migration و seed موفق؛ اجرای دوم، backup در پوشهٔ `backups` کنار DB، پیام `Startup migrations applied=0`، بدون seed دوباره یا خطا. این مشاهده به‌تنهایی آزمایش ارتقای DB قدیمی یا restore نیست. قفل فایل روی Windows، ارتقای DB قدیمی، restore و رفتار گوشی واقعی همچنان **UNVERIFIED** هستند. این راهنما نصب‌کننده یا نسخهٔ انتشار نیست؛ [وضعیت](SAFE_DB_UPGRADE_STATUS.md) را ببینید.

## ۱. آماده‌سازی و نسخهٔ مستقل

1. یک دیتابیس **آزمایشی قدیمی** انتخاب کنید که با نسخهٔ قبلی سرور ساخته شده، حاوی حساب‌ها و پرداخت‌های ساختگی شناخته‌شده است و می‌توانید با آن وارد شوید. از دیتابیس واقعی، کپی اطلاعات واقعی، `gaj_db.db`، شماره یا رمز واقعی استفاده نکنید.
2. سرور قدیمی، سرور جدید، ابزارهای SQLite و هر برنامهٔ دیگری که به آن فایل متصل است را ببندید. مطمئن شوید هیچ دستگاه دیگری به آن وصل نیست. در صورت خطای قفل، توقف کنید؛ فایل را در حال استفاده کپی یا بازنویسی نکنید و کورکورانه retry نکنید.
3. پروژهٔ همین شاخه و یک محیط Python آماده با وابستگی‌های موجود سرور را روی PC داشته باشید. PowerShell را از ریشهٔ پروژه باز کنید. این دستورها فرض می‌کنند Python محیط در `.venv\Scripts\python.exe` است. لانچر `run_server.bat` را برای این آزمایش استفاده نکنید: آن لانچر مسیر ثابت و دیتابیس seedشدهٔ خودش را انتخاب می‌کند.
4. مسیر زیر را **فقط با مسیر دیتابیس آزمایشی قدیمی خودتان** جایگزین کنید. دستور از SQLite backup API یک snapshot سازگار می‌سازد؛ این روش حتی در حالت WAL، فایل اصلی را به‌تنهایی کپی نمی‌کند. مقصد باید وجود نداشته باشد و هیچ فایل موجودی بازنویسی نمی‌شود.

   ```powershell
   $old = 'C:\kharazmi-test\old-test.sqlite3'  # فقط فایل ساختگی قدیمی خودتان
   $root = (Get-Location).Path
   $python = Join-Path $root '.venv\Scripts\python.exe'
   $dir = Join-Path $root 'test-data\upgrade-check'
   New-Item -ItemType Directory -Path $dir -Force | Out-Null
   $testDb = Join-Path $dir 'old-test-copy.sqlite3'
   $env:UPGRADE_SOURCE = $old
   $env:UPGRADE_TARGET = $testDb
   @'
import os, pathlib, sqlite3
from contextlib import closing
src = pathlib.Path(os.environ['UPGRADE_SOURCE']).resolve()
dst = pathlib.Path(os.environ['UPGRADE_TARGET']).resolve()
if not src.is_file() or src.name.lower() == 'gaj_db.db' or dst.exists() or src == dst:
    raise SystemExit('Check source and destination; no existing destination may be overwritten')
with closing(sqlite3.connect(src.as_uri() + '?mode=ro', uri=True, timeout=5)) as a:
    if a.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise SystemExit('Source integrity check failed')
    with closing(sqlite3.connect(dst)) as b:
        a.backup(b)
        if b.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise SystemExit('Snapshot integrity check failed')
print('Synthetic snapshot verified')
'@ | & $python -
   if ($LASTEXITCODE -ne 0) { throw 'Snapshot failed; stop here.' }
   ```

5. **پیش از ارتقا**، snapshot آزمایشی را جداگانه روی یک دیسک دیگر یا USB کپی کنید و وجود آن را کنترل کنید. مثلاً پس از جایگزین‌کردن مسیر USB با مسیر موجود خودتان:

   ```powershell
   Copy-Item -LiteralPath $testDb -Destination 'E:\kharazmi-test-backup\old-test-copy.sqlite3'
   ```

   اگر کپی یا بررسی ناموفق بود، ادامه ندهید. این کپی مستقل را با نسخهٔ در حال آزمایش اشتباه نگیرید و مرتب backupهای مستقل بگیرید.

## ۲. اجرای سرور جدید روی کپی

در همان PowerShell از ریشهٔ پروژه، بعد از بررسی اینکه `$testDb` همان کپی آزمایشی است:

```powershell
if (-not (Test-Path -LiteralPath $testDb -PathType Leaf)) { throw 'Test copy missing; stop.' }
$env:DATABASE_URL = 'sqlite:///' + $testDb.Replace('\', '/')
$env:JWT_SECRET_KEY = 'synthetic-upgrade-test-key-not-for-production'
$env:ENV = 'test'
$env:KHARAZMI_UPLOAD_ROOT = Join-Path $dir 'uploads'
Push-Location (Join-Path $root 'Kharazmi_Server')
& $python -m uvicorn main:app --host 127.0.0.1 --port 8000
Pop-Location
```

این فرمان فقط از همان PC قابل دسترسی است. اگر تست گوشی خواستید، بعداً و فقط روی Wi-Fi خصوصی، با راهنمای [Windows و Wi-Fi](WINDOWS_TEST_GUIDE.md) و دادهٔ ساختگی عمل کنید؛ HTTP رمزنگاری نشده است. پورت مشغول یا وجود سرور دیگر نشانهٔ آن است که باید پیش از ادامه بررسی کنید.

### چه چیزی را بررسی کنم؟

- هنگام startup باید خطوط `Startup migration version=... count=...` دیده شود. در اجرای بعدی، اگر migration جدیدی نباشد، `Startup migrations applied=0` دیده می‌شود. `Unknown password formats: N` صرفاً تعداد قالب‌های ناشناخته است؛ پسوردی خودکار تبدیل نمی‌شود.
- `Startup legacy_ambiguous_payment_groups=N` و `Skipped ambiguous rows: N` تعداد موارد احتمالیِ نیازمند بررسی دستی را نشان می‌دهند. اگر ایندکس یکتای قدیمی باشد، `Startup warning legacy_unique_payment_index=1` دیده می‌شود؛ آن ایندکس فعلاً حفظ می‌شود. این اعداد به‌تنهایی مجوز تغییر یا ادغام داده نیستند.
- برای دیتابیس موجود، backup خودکار **پیش از مهاجرت** در پوشهٔ `test-data\upgrade-check\backups` ساخته می‌شود؛ نام نمونه `old-test-copy-<UTC timestamp>-<unique id>.sqlite3` است. زمان در نام UTC است. موفقیت startup الزاماً مسیر backup را چاپ نمی‌کند: با File Explorer یا فرمان زیر وجود فایل را بررسی و **مسیر backup اولین اجرا** را یادداشت کنید. هر startup می‌تواند backup تازه‌ای بسازد؛ پیش‌فرض نگهداری ۱۰ فایل است (`KHARAZMI_BACKUP_KEEP`). پیش از اجرای مجدد، backup موردنیاز را روی دیسک/USB دیگر نیز نگه دارید.

  ```powershell
  Get-ChildItem -LiteralPath (Join-Path $dir 'backups') -Filter 'old-test-copy-*.sqlite3' |
      Sort-Object LastWriteTime | Select-Object Name, Length, LastWriteTime
  ```

- اگر backup اولیه شکست بخورد، `Startup backup error` نوع خطا و دلیل خلاصه و پاک‌سازی‌شده را نشان می‌دهد و دو خط بعد مسیر دیتابیس و پوشهٔ backup را چاپ می‌کنند. متن خام exception و محتویات دیتابیس چاپ نمی‌شوند. مسیرها ممکن است اطلاعات محیط شما را آشکار کنند؛ پیش از اشتراک‌گذاری، بخش‌های حساس مسیر را حذف کنید. خطای backup موجب توقف می‌شود و migration اجرا نمی‌شود.
- اگر startup شکست خورد، سرور نباید شروع شود. پیام `Startup upgrade failed. Backup: ...` مسیر backup را نشان می‌دهد؛ اگر backup اولیه ناموفق باشد ممکن است این مسیر وجود نداشته باشد. `Startup stopped; restore could not be verified` یعنی بازیابی خودکار تأیید نشده است: متوقف شوید و از backup مستقل و روش زیر استفاده کنید؛ ادامه یا retry کورکورانه نکنید.
- خطای session cleanup، reminder یا live worker هشدار است و با خطای migration فرق دارد. برای گزارش، نسخه و تعداد و نتیجه را ثبت کنید؛ رمز، شماره، نام، مبلغ یا دادهٔ واقعی را ارسال نکنید.

## ۳. آزمایش پس از ارتقا

1. در `http://127.0.0.1:8000/docs` پاسخ سرور را ببینید و با حساب‌های **از قبل موجود و ساختگی** همان دیتابیس آزمایشی وارد شوید. اگر رمز قالب ناشناخته دارد، خودکار تبدیل نمی‌شود؛ بدون حدس‌زدن رمز، از رویهٔ reset مورد تأیید در [راهنمای مشتری](CUSTOMER_DATABASE_GUIDE.md) و فقط برای حساب آزمایشی استفاده کنید.
2. شعبه، قوانین و قیمت‌های سفارشی ساختگی و چند رکورد قدیمی را با یادداشت‌های قبل از ارتقا مقایسه کنید. مقادیر غیرحساس را کنترل کنید، نه دادهٔ واقعی.
3. با نقش مجاز، یک پرداخت **ساختگی** را روی دانش‌آموز و ثبت‌نام آزمایشی ثبت کنید؛ رسید، موجودی کیف و وضعیت قسط مربوط را با انتظار قبل/بعد مقایسه کنید. اگر کلاینت امکان تکرار با همان کلید idempotency را دارد، retry همان درخواست باید نتیجهٔ قبلی بدهد و دوباره شارژ نکند؛ تغییر مبلغ، دانش‌آموز یا روش با همان کلید باید رد شود. از یک کلید تازه برای پرداخت واقعاً جدید استفاده کنید. هیچ تراکنش بانکی یا دادهٔ واقعی استفاده نکنید.
4. با `Ctrl+C` سرور را کامل متوقف و دوباره همان فرمان را اجرا کنید. migration/seed نباید دوباره اعمال شود؛ backup تازه ممکن است ساخته شود. jobهای عادی یادآوری و live worker از مهاجرت جدا هستند و ممکن است داده‌های کاری را تغییر دهند؛ انتظار no-op بودن کل برنامه را نداشته باشید.

## ۴. بازیابی دستی از backup روی کپی آزمایشی

**این کار تمام تغییرات پس از زمان backup، از جمله پرداخت‌های آزمایشی بعدی، را برمی‌گرداند.** سرور و تمام اتصال‌ها را کامل ببندید؛ در صورت وجود قفل ادامه ندهید. ابتدا backup انتخاب‌شده را بدون تغییر در محل امن دیگری هم نگه دارید. فایل اصلی قدیمی و کپی خارجی را بازنویسی نکنید.

در PowerShell از ریشهٔ پروژه، `$testDb` باید همچنان کپی آزمایشی مرحلهٔ ۱ باشد. نام دقیق backup **پیش از ارتقا** را از فهرست مرحلهٔ ۲ انتخاب و در متغیر زیر جایگزین کنید؛ جدیدترین فایل لزوماً backup پیش از ارتقا نیست:

```powershell
$backup = 'C:\path\to\upgrade-check\backups\old-test-copy-TIMESTAMP-ID.sqlite3'
$env:RESTORE_BACKUP = $backup
$env:RESTORE_TARGET = $testDb
Push-Location (Join-Path $root 'Kharazmi_Server')
@'
import os
from pathlib import Path
from services.sqlite_backup import restore_database
backup = Path(os.environ['RESTORE_BACKUP']).resolve()
target = Path(os.environ['RESTORE_TARGET']).resolve()
if target.name != 'old-test-copy.sqlite3' or backup == target:
    raise SystemExit('Refusing unexpected test target')
restore_database(backup, target)
print('Test restore verified')
'@ | & $python -
Pop-Location
if ($LASTEXITCODE -ne 0) { throw 'Restore failed or was not verified; stop.' }
```

این تابع صحت SQLite، تعداد ردیف جدول‌های کلیدی و تطابق منطقی backup و مقصد را بررسی می‌کند. اگر موفق نشد، سرور را اجرا نکنید؛ علت قفل یا فایل backup را بررسی کنید و backup مستقل را نگه دارید. برای بررسی نسخهٔ بازگردانده‌شده از نسخهٔ **قدیمی** سرور و همان دادهٔ ساختگی استفاده کنید؛ اجرای نسخهٔ جدید دوباره مهاجرت را آغاز می‌کند.

## ۵. گزارش نتیجه

نسخه/commit، اینکه از DB ساختگی قدیمی استفاده شد، تعداد migrationها و هشدارها، وجود backup مستقل، نتیجهٔ login/پرداخت/اجرای دوم و نتیجهٔ restore را گزارش کنید. از داده، رمز و شماره عکس یا متن نفرستید. نتیجهٔ این آزمایش Windows، گوشی و هر مشکل قفل فایل را جداگانه ثبت کنید؛ صرف سبز بودن CI اثبات آن‌ها نیست.
