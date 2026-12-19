# بازسازی دوبارهٔ رابط Android — چک‌لیست مستقل

این فهرست به گذر دوم اشاره دارد؛ چک‌لیست بازطراحی قبلی سابقهٔ جداگانه است. مرجع هر کار: [نقشهٔ اجباری مهارت‌ها](../../../../AGENTS.md). تنها دامنه، Android «خوارزمی دیزاین جدید» است. مبنای مقایسه: PR #31، قبل از شروع گذر دوم.

## موج ۱ — ورود و تنظیمات حساب (۲ از ۵۴ مقصد)

**پیش‌پرواز:** ورود و دسترسی‌های فعلی، تنظیمات حساب و پنجره‌های مربوط | Android بومی | مستقیم: `ui-ux-pro-max`، `design-system`، `writing-guidelines` | اقتباس: سلسله‌مراتب از `imagegen-frontend-mobile`، هدف لمس از `mobile-native`، موارد مرزی از `break-ui` | وب، Expo، Swift، انتشار و تصویر جدید خارج از دامنه | RTL، فرم اسکرول‌پذیر، تفکیک اقدام اصلی و مسیرهای فرعی، حفظ شناسه و نوع View، نوع ورودی، نمایش/پنهان‌سازی رمز و رفتار انصراف.

- **ورود:** سربرگ بدون هم‌پوشانی تنظیمات سرور، فرم مستقل کارکنان، پرتال‌های آموزشی در سطح جدا، لینک ثبت‌نام با هدف لمس مستقل. پنجرهٔ نشانی سرور توضیح دارد و ورودی آن LTR باقی مانده است.
- **تنظیمات حساب:** کارت‌های حساب، اطلاعات نرم‌افزار و نشست دستگاه؛ خروج جدا از اقدام‌های عادی. هر دو فرم تغییر شماره/رمز اسکرول می‌شوند و عنوان تکراری ندارند؛ ورودی‌های محرمانه همچنان در وضعیت صفحه ذخیره نمی‌شوند.
- **کنترل تغییر منطق:** Kotlin، Manifest، سرور و DB دست نخورده‌اند. شناسه‌ها، نوع کنترل‌ها، کیبورد ورودی و مسیرهای فعلی حفظ شده‌اند. بیلد و آزمون دستگاه انجام نشده؛ متن بزرگ، TalkBack، دو تم و رفتار با کیبورد باید روی دستگاه بررسی شوند.

## صفحه‌ها (۵۴ مقصد)

- [x] 1. ورود و انتخاب مسیر کاربر — `LoginActivity`
- [ ] 2. خانهٔ مدیریت و منشی — `MainActivity`
- [ ] 3. خانهٔ معلم — `TeacherDashboardActivity`
- [ ] 4. داشبورد مدیریت — `AdminDashboardActivity`
- [ ] 5. فهرست دانش‌آموزان یا معلمان — `PersonListActivity`
- [ ] 6. ثبت دانش‌آموز — `StudentRegisterActivity`
- [ ] 7. پروندهٔ دانش‌آموز — `StudentProfileActivity`
- [ ] 8. ویرایش دانش‌آموز — `EditStudentActivity`
- [ ] 9. ثبت‌نام معلم — `TeacherRegisterActivity`
- [ ] 10. پروندهٔ معلم — `TeacherProfileActivity`
- [ ] 11. ویرایش معلم — `EditTeacherActivity`
- [ ] 12. مدیریت دسترسی معلمان — `TeacherCredentialsActivity`
- [ ] 13. معلمان در انتظار تأیید — `PendingTeachersActivity`
- [ ] 14. دفترچهٔ تلفن اولیا — `ParentContactsActivity`
- [ ] 15. آرشیو افراد — `PeopleArchiveActivity`
- [ ] 16. مدیریت و فهرست کلاس‌ها — `ClassManagementActivity`
- [ ] 17. ساخت کلاس — `AddClassActivity`
- [ ] 18. داشبورد کلاس — `ClassDashboardActivity`
- [ ] 19. مدیریت اولیه کلاس — `ClassSetupActivity`
- [ ] 20. جزئیات کلاس — `ClassDetailActivity`
- [ ] 21. حضور و غیاب، ثبت یا اصلاح جلسه — `AttendanceActivity`
- [ ] 22. تاریخچهٔ جلسات — `SessionHistoryActivity`
- [ ] 23. تاریخچهٔ جلسات ادمین — `AdminSessionHistoryActivity`
- [ ] 24. کلاس‌های در انتظار تأیید — `PendingClassesActivity`
- [ ] 25. بررسی نهایی کلاس — `PendingClassDetailActivity`
- [ ] 26. درخواست‌های حذف — `DeletionRequestsActivity`
- [ ] 27. کلاس‌های حذف‌شده — `ArchivedClassesActivity`
- [ ] 28. گزارش کلاس حذف‌شده — `ArchivedClassDetailActivity`
- [ ] 29. کلاس‌های در حال برگزاری — `LiveClassesActivity`
- [ ] 30. کلاس زنده — `LiveClassActivity`
- [ ] 31. جزئیات زندهٔ کلاس — `LiveRosterActivity`
- [ ] 32. جزئیات مالی دانش‌آموز در کلاس — `StudentClassFinanceActivity`
- [ ] 33. صدور و مشاهدهٔ رسید — `InvoiceActivity`
- [ ] 34. مدیریت تراکنش‌ها — `TransactionManageActivity`
- [ ] 35. داشبورد بدهکاران — `DebtorsActivity`
- [ ] 36. یادآوری اقساط — `DunningActivity`
- [ ] 37. تنظیم تعرفه و سهم‌ها — `ShareConfigActivity`
- [ ] 38. گزارش‌ها و خروجی‌ها — `ReportActivity`
- [ ] 39. آمار و نمودارها — `ChartActivity`
- [ ] 40. هشدارهای نظارتی — `AuditDashboardActivity`
- [ ] 41. تاریخچهٔ تغییرات مالی — `AuditTrailActivity`
- [ ] 42. پرتال دانش‌آموز — `StudentPortalActivity`
- [ ] 43. پرتال اولیا — `ParentPortalActivity`
- [ ] 44. ثبت نمره — `SubmitGradeActivity`
- [ ] 45. تکالیف و تحویل‌ها — `HomeworkActivity`
- [ ] 46. آزمون آنلاین و کارنامه — `ExamActivity`
- [ ] 47. تقویم آموزشی و برنامهٔ هفتگی — `CalendarActivity`
- [ ] 48. مرکز اعلان‌ها — `NotificationCenterActivity`
- [ ] 49. پیام‌رسان داخلی — `MessageActivity`
- [ ] 50. ارسال و تاریخچهٔ پیامک — `SmsActivity`
- [ ] 51. مدیریت سرنخ‌ها (CRM) — `CrmLeadsActivity`
- [x] 52. تنظیمات — `SettingsActivity`
- [ ] 53. تنظیمات آموزشگاه — `InstituteSettingsActivity`
- [ ] 54. کتابخانهٔ سیستم طراحی — `DesignSystemActivity`
