# نقشهٔ صفحه‌های اندروید خوارزمی

**دامنه:** فقط `tahvili/خوارزمی دیزاین جدید`؛ این سند موجودی رابط فعلی است، نه طرح جدید. مبنا: کد نسخهٔ ۱.۰.۶ و Manifest پس از فیکس جلسه. بررسی ایستا انجام شده؛ مسیرها با دستگاه اجرا نشده‌اند.

**پوشش:** ۵۶ مقصد مستقل (Activity)، به‌همراه تب‌ها، فرم‌ها و پنجره‌های پوشش‌داده‌شده در ضمیمهٔ فنی. دو حالت نمای فهرست افراد و حالت‌های درون‌صفحه‌ای یک Activity به‌شمار می‌آیند، نه صفحهٔ مستقل.

برای فهرست جداگانهٔ تب‌ها، دیالوگ‌ها، اجزای XML و رفرنس‌های ناوبری، [ضمیمهٔ فنی](android-ui-reference.md) را ببینید. [مشخصات هر صفحه و ارجاع به مهارت‌ها](screen-design-specs.md) و [چک‌لیست پیشرفت](redesign-checklist.md) نیز جداگانه ثبت شده‌اند.

## مسیرهای اصلی

- **مدیر و منشی:** ورود ← خانهٔ مدیریت/منشی ← ثبت‌نام و کلاس، فهرست افراد، عملیات روزمره، گزارش و تنظیمات. داشبورد مدیریت مقصد جداگانه‌ای است؛ مجوزهای مدیر و منشی یکسان نیستند.
- **معلم:** ورود ← خانهٔ معلم ← کلاس و حضور، تاریخچه و اصلاح جلسه. ورود به اصلاح جلسه از خانهٔ مدیریت/منشی نیز ممکن است؛ انتخاب دانش‌آموز، انتخاب جلسه و تأیید حذف/درخواست حذف پنجره‌اند، نه Activity جدا.
- **دانش‌آموز و اولیا:** ورودی‌های جدا در صفحهٔ ورود ← پرتال نقش ← ورود با کد/رمز یک‌بارمصرف و بخش‌های آموزشی و مالی در همان پرتال. پرتال اولیا امکان جابه‌جایی بین فرزندان هم دارد.
- **عملیات مالی:** پروندهٔ دانش‌آموز ← مالی عمومی یا جزئیات مالی کلاس؛ پروندهٔ معلم ← تسویه‌حساب. رسید، حواله و جریان‌های دارای تأیید باید در بازطراحی از هم تفکیک بمانند.

## فهرست همهٔ مقصدها

عنوان‌های فارسی نام کاربردی صفحه‌اند و لزوماً متن دقیق سربرگ فعلی نیستند. هر XML و کلاس به سورس خودش پیوند دارد.

### ورود و صفحه‌های شروع (4 مقصد)

| ردیف | صفحه | کلاس | چیدمان |
|---:|---|---|---|
| 1 | ورود و انتخاب مسیر کاربر | [`LoginActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/LoginActivity.kt) | [`activity_login.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_login.xml) |
| 2 | خانهٔ مدیریت و منشی | [`MainActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MainActivity.kt) | [`activity_main.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_main.xml) |
| 3 | خانهٔ معلم | [`TeacherDashboardActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherDashboardActivity.kt) | [`activity_teacher_dashboard.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_teacher_dashboard.xml) |
| 4 | داشبورد مدیریت | [`AdminDashboardActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AdminDashboardActivity.kt) | [`activity_admin_dashboard.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_admin_dashboard.xml) |

### دانش‌آموز، معلم و اولیا (11 مقصد)

| ردیف | صفحه | کلاس | چیدمان |
|---:|---|---|---|
| 5 | فهرست دانش‌آموزان یا معلمان | [`PersonListActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PersonListActivity.kt) | [`activity_person_list.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_person_list.xml) |
| 6 | ثبت دانش‌آموز | [`StudentRegisterActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentRegisterActivity.kt) | [`activity_student_register.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_student_register.xml) |
| 7 | پروندهٔ دانش‌آموز | [`StudentProfileActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentProfileActivity.kt) | [`activity_student_profile.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_student_profile.xml) |
| 8 | ویرایش دانش‌آموز | [`EditStudentActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/EditStudentActivity.kt) | [`activity_edit_student.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_edit_student.xml) |
| 9 | ثبت‌نام معلم | [`TeacherRegisterActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherRegisterActivity.kt) | [`activity_teacher_register.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_teacher_register.xml) |
| 10 | پروندهٔ معلم | [`TeacherProfileActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherProfileActivity.kt) | [`activity_teacher_profile.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_teacher_profile.xml) |
| 11 | ویرایش معلم | [`EditTeacherActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/EditTeacherActivity.kt) | [`activity_edit_teacher.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_edit_teacher.xml) |
| 12 | مدیریت دسترسی معلمان | [`TeacherCredentialsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherCredentialsActivity.kt) | [`activity_teacher_credentials.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_teacher_credentials.xml) |
| 13 | معلمان در انتظار تأیید | [`PendingTeachersActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingTeachersActivity.kt) | [`activity_pending_teachers.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_pending_teachers.xml) |
| 14 | دفترچهٔ تلفن اولیا | [`ParentContactsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ParentContactsActivity.kt) | [`activity_parent_contacts.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_parent_contacts.xml) |
| 15 | آرشیو افراد | [`PeopleArchiveActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PeopleArchiveActivity.kt) | [`activity_people_archive.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_people_archive.xml) |

### کلاس، جلسه و حضور (18 مقصد)

| ردیف | صفحه | کلاس | چیدمان |
|---:|---|---|---|
| 16 | مدیریت و فهرست کلاس‌ها | [`ClassManagementActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassManagementActivity.kt) | [`activity_class_management.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_class_management.xml) |
| 17 | ساخت کلاس | [`AddClassActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AddClassActivity.kt) | [`activity_add_class.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_add_class.xml) |
| 18 | داشبورد کلاس | [`ClassDashboardActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDashboardActivity.kt) | [`activity_class_dashboard.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_class_dashboard.xml) |
| 19 | مدیریت اولیه کلاس | [`ClassSetupActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassSetupActivity.kt) | [`activity_class_setup.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_class_setup.xml) |
| 20 | جزئیات کلاس | [`ClassDetailActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt) | [`activity_class_detail.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_class_detail.xml) |
| 21 | حضور و غیاب، ثبت یا اصلاح جلسه | [`AttendanceActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AttendanceActivity.kt) | [`activity_attendance.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_attendance.xml) |
| 22 | تاریخچهٔ جلسات | [`SessionHistoryActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SessionHistoryActivity.kt) | [`activity_session_history.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_session_history.xml) |
| 23 | تاریخچهٔ جلسات ادمین | [`AdminSessionHistoryActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AdminSessionHistoryActivity.kt) | [`activity_admin_session_history.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_admin_session_history.xml) |
| 24 | کلاس‌های در انتظار تأیید | [`PendingClassesActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingClassesActivity.kt) | [`activity_pending_classes.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_pending_classes.xml) |
| 25 | بررسی نهایی کلاس | [`PendingClassDetailActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingClassDetailActivity.kt) | [`activity_pending_class_detail.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_pending_class_detail.xml) |
| 26 | درخواست‌های حذف | [`DeletionRequestsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DeletionRequestsActivity.kt) | [`activity_deletion_requests.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_deletion_requests.xml) |
| 27 | کلاس‌های حذف‌شده | [`ArchivedClassesActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ArchivedClassesActivity.kt) | [`activity_archived_classes.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_archived_classes.xml) |
| 28 | گزارش کلاس حذف‌شده | [`ArchivedClassDetailActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ArchivedClassDetailActivity.kt) | [`activity_archived_class_detail.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_archived_class_detail.xml) |
| 29 | کلاس‌های در حال برگزاری | [`LiveClassesActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/LiveClassesActivity.kt) | [`activity_live_classes.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_live_classes.xml) |
| 30 | کلاس زنده | [`LiveClassActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/LiveClassActivity.kt) | [`activity_live_class.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_live_class.xml) |
| 31 | جزئیات زندهٔ کلاس | [`LiveRosterActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/LiveRosterActivity.kt) | [`activity_live_roster.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_live_roster.xml) |
| 55 | جست‌وجو و اصلاح جلسات گذشته و ثبت جلسهٔ جاافتاده | [`PastSessionsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PastSessionsActivity.kt) | [`activity_past_sessions.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_past_sessions.xml) |
| 56 | حضور و غیاب امروز | [`TodayAttendanceActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TodayAttendanceActivity.kt) | [`activity_today_attendance.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_today_attendance.xml) |
| 57 | قوانین و یادآورها | [`AutomationRulesActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AutomationRulesActivity.kt) | [`activity_automation_rules.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_automation_rules.xml) |
| 58 | نرخ پیشنهادی مدیر | [`RateAdviceActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/RateAdviceActivity.kt) | [`activity_rate_advice.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_rate_advice.xml) |
| 59 | پروفایل شخصی معلم | [`TeacherSelfProfileActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherSelfProfileActivity.kt) | [`activity_teacher_self_profile.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_teacher_self_profile.xml) |
| 60 | گزارش‌های تحلیلی | [`AnalyticalReportsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AnalyticalReportsActivity.kt) | [`activity_analytical_reports.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_analytical_reports.xml) |

### مالی، گزارش و نظارت (10 مقصد)

| ردیف | صفحه | کلاس | چیدمان |
|---:|---|---|---|
| 32 | جزئیات مالی دانش‌آموز در کلاس | [`StudentClassFinanceActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentClassFinanceActivity.kt) | [`activity_student_class_finance.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_student_class_finance.xml) |
| 33 | صدور و مشاهدهٔ رسید | [`InvoiceActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InvoiceActivity.kt) | [`activity_invoice.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_invoice.xml) |
| 34 | مدیریت تراکنش‌ها | [`TransactionManageActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TransactionManageActivity.kt) | [`activity_transaction_manage.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_transaction_manage.xml) |
| 35 | داشبورد بدهکاران | [`DebtorsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DebtorsActivity.kt) | [`activity_debtors.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_debtors.xml) |
| 36 | یادآوری اقساط | [`DunningActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DunningActivity.kt) | [`activity_dunning.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_dunning.xml) |
| 37 | تنظیم تعرفه و سهم‌ها | [`ShareConfigActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ShareConfigActivity.kt) | [`activity_share_config.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_share_config.xml) |
| 38 | گزارش‌ها و خروجی‌ها | [`ReportActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ReportActivity.kt) | [`activity_report.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_report.xml) |
| 39 | آمار و نمودارها | [`ChartActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ChartActivity.kt) | [`activity_chart.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_chart.xml) |
| 40 | هشدارهای نظارتی | [`AuditDashboardActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AuditDashboardActivity.kt) | [`activity_audit_dashboard.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_audit_dashboard.xml) |
| 41 | تاریخچهٔ تغییرات مالی | [`AuditTrailActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AuditTrailActivity.kt) | [`activity_audit_trail.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_audit_trail.xml) |

### آموزش، ارتباطات و پرتال‌ها (10 مقصد)

| ردیف | صفحه | کلاس | چیدمان |
|---:|---|---|---|
| 42 | پرتال دانش‌آموز | [`StudentPortalActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentPortalActivity.kt) | [`activity_student_portal.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_student_portal.xml) |
| 43 | پرتال اولیا | [`ParentPortalActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ParentPortalActivity.kt) | [`activity_parent_portal.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_parent_portal.xml) |
| 44 | ثبت نمره | [`SubmitGradeActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SubmitGradeActivity.kt) | [`activity_submit_grade.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_submit_grade.xml) |
| 45 | تکالیف و تحویل‌ها | [`HomeworkActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/HomeworkActivity.kt) | [`activity_homework_list.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_homework_list.xml) |
| 46 | آزمون آنلاین و کارنامه | [`ExamActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ExamActivity.kt) | [`activity_exam_list.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_exam_list.xml) |
| 47 | تقویم آموزشی و برنامهٔ هفتگی | [`CalendarActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CalendarActivity.kt) | [`activity_calendar.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_calendar.xml) |
| 48 | مرکز اعلان‌ها | [`NotificationCenterActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/NotificationCenterActivity.kt) | [`activity_notification_list.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_notification_list.xml) |
| 49 | خوارزمی‌گپ | [`MessageActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MessageActivity.kt) | [`activity_message_list.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_message_list.xml) |
| 50 | ارسال و تاریخچهٔ پیامک | [`SmsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SmsActivity.kt) | [`activity_sms.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_sms.xml) |
| 51 | مدیریت سرنخ‌ها (CRM) | [`CrmLeadsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CrmLeadsActivity.kt) | [`activity_crm_leads.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_crm_leads.xml) |

### تنظیمات و ابزار طراحی (3 مقصد)

| ردیف | صفحه | کلاس | چیدمان |
|---:|---|---|---|
| 52 | تنظیمات | [`SettingsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SettingsActivity.kt) | [`activity_settings.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_settings.xml) |
| 53 | تنظیمات آموزشگاه | [`InstituteSettingsActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InstituteSettingsActivity.kt) | [`activity_institute_settings.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_institute_settings.xml) |
| 54 | کتابخانهٔ سیستم طراحی | [`DesignSystemActivity`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DesignSystemActivity.kt) | [`activity_design_system.xml`](../../KharazmiAdmin/app/src/main/res/layout/activity_design_system.xml) |

## بستهٔ مهارت‌ها: کاربرد در مرحلهٔ بعد

بستهٔ `design-skills-pack.zip` روی `main` استخراج و بررسی شد: ۶ بخش و ۴۴ فایل `SKILL.md`. ابزارها و اسکریپت‌های بسته اجرا نشدند.

| مرجع | کاربرد برای خوارزمی |
|---|---|
| `ui-ux-pro-max`، `design-system` و `brand` | توکن‌های پایه/معنایی/اجزا، تایپوگرافی فارسی، کنتراست، اندازهٔ هدف لمسی، فرم‌ها و اجزای مشترک. |
| `animation-performance` و `review-animations` | بازخورد دیداریِ سریع، حرکت فقط در خدمت فهم تغییر، رعایت کاهش حرکت و پرهیز از تکان چیدمان هنگام بارگذاری. |
| `imagegen-frontend-mobile` | ماکاپ Android-native برای جریان‌های کامل، با هویت ثابت بین صفحه‌ها، نه جایگزین پیاده‌سازی. |
| بخش‌های Web، React، Vercel، استخراج وب و Image-to-Code وب | فقط اصول قابل انتقال مثل سلسله‌مراتب و دسترس‌پذیری؛ این اپ Kotlin/XML است و به وب یا React منتقل نمی‌شود. فرمان‌های انتشار و واکشی وب داخل بسته جزو این کار نیستند. |

**ترتیب پیشنهادی پس از تأیید:** سیستم طراحی و اجزای مشترک → ورود و خانه‌های نقش‌ها → کلاس، حضور و اصلاح جلسه → پرونده‌ها و امور مالی → پرتال‌ها و آموزش → گزارش‌ها و تنظیمات. برای هر جریان، حالت خالی/بارگذاری/آفلاین/خطا و مجوز، راست‌به‌چپ، فونت بزرگ و مبالغ مثبت و منفی جداگانه بررسی شوند.
