# ضمیمهٔ فنی نقشهٔ صفحه‌های اندروید

[بازگشت به فهرست همهٔ صفحه‌ها](android-screen-inventory.md)

## تب‌ها و حالت‌های درون‌صفحه‌ای

| Activity | تب‌ها به ترتیب تعریف |
|---|---|
| `ClassDetailActivity` | اطلاعات کلی / دانش‌آموزان / تاریخچهٔ جلسات |
| `SmsActivity` | ارسال پیامک جدید / تاریخچه پیامک‌ها |
| `StudentProfileActivity` | مشخصات / مالی و شهریه / کارنامه / اقساط / ارتباطات / تایم‌لاین |
| `TeacherProfileActivity` | کلاس‌ها و آمار / تسویه‌حساب / ارتباطات |
| `TransactionManageActivity` | پرداختی‌ها / برداشت‌ها و هزینه‌ها / %1$s (%2$d) |

- `PersonListActivity`: حالت فهرست دانش‌آموز و فهرست معلم با `MODE`.
- `AttendanceActivity`: ثبت جلسه و ویرایش از مسیر کد یا جست‌وجوی دانش‌آموز؛ جزئیات/چاپ نتیجه داخل دیالوگ.
- `StudentPortalActivity` و `ParentPortalActivity`: احراز هویت و داشبورد نقش؛ پنجره‌های کلاس‌ها، حضور، نمره‌ها، تکالیف، آزمون‌ها، اقساط و اعلان‌ها؛ انتخاب فرزند در پرتال اولیا.
- `HomeworkActivity`: فهرست/ایجاد تکلیف، جزئیات و مرور فایل قبل از تحویل؛ چون فهرست واقعی تحویل‌های معلم در قرارداد این نما موجود نیست، ردیف یا نمرهٔ نمونه نمایش داده نمی‌شود.
- `ExamActivity`: فهرست آزمون، پاسخ‌گویی، مرور قبل از تحویل و کارنامه؛ `MessageActivity`: فهرست گفتگو و جزئیات گفتگو.
- پیام‌های تأیید، خطا، انتخاب تاریخ و انتخاب‌های چندمرحله‌ای، جزو سطح طراحی هستند ولی به‌شمار Activity اضافه نشده‌اند.

## رفرنس‌های ناوبری از کد

رفرنس استاتیک به کلاس مقصد الزاماً به معنی مسیر قابل استفاده برای همهٔ نقش‌ها نیست. «—» یعنی مقصد در Manifest ثبت شده ولی رفرنس مستقیم `::class.java` در منابع اصلی پیدا نشد؛ در اجرا و با نقش مناسب بررسی شود.

| مقصد | فایل‌های دارای اشارهٔ مستقیم |
|---|---|
| `LoginActivity` | BaseActivity, SettingsActivity |
| `MainActivity` | EditStudentActivity, LoginActivity |
| `TeacherDashboardActivity` | EditStudentActivity, LoginActivity |
| `AdminDashboardActivity` | MainActivity |
| `PersonListActivity` | AdminDashboardActivity, ClassManagementActivity, MainActivity |
| `StudentRegisterActivity` | MainActivity, TeacherDashboardActivity |
| `StudentProfileActivity` | AttendanceActivity, AuditTrailActivity, ClassDetailActivity, ClassSetupActivity, DebtorsActivity, LiveClassActivity, LiveRosterActivity, MainActivity, ParentContactsActivity, PersonListActivity, ReportActivity |
| `EditStudentActivity` | StudentProfileActivity |
| `TeacherRegisterActivity` | LoginActivity, MainActivity |
| `TeacherProfileActivity` | MainActivity, PersonListActivity, ReportActivity |
| `EditTeacherActivity` | TeacherProfileActivity |
| `TeacherCredentialsActivity` | SettingsActivity |
| `PendingTeachersActivity` | MainActivity |
| `ParentContactsActivity` | MainActivity |
| `PeopleArchiveActivity` | MainActivity |
| `ClassManagementActivity` | MainActivity, SubmitGradeActivity |
| `AddClassActivity` | ClassManagementActivity, MainActivity, TeacherDashboardActivity |
| `ClassDashboardActivity` | — |
| `ClassSetupActivity` | AddClassActivity, ClassDashboardActivity, ClassDetailActivity, TeacherDashboardActivity |
| `ClassDetailActivity` | AuditDashboardActivity, ClassManagementActivity, MainActivity, TeacherDashboardActivity, TeacherProfileActivity |
| `AttendanceActivity` | ClassDashboardActivity, ClassDetailActivity, MainActivity, PastSessionDialogs |
| `SessionHistoryActivity` | ClassDashboardActivity |
| `AdminSessionHistoryActivity` | — |
| `PendingClassesActivity` | ClassSetupActivity, MainActivity |
| `PendingClassDetailActivity` | — |
| `DeletionRequestsActivity` | MainActivity |
| `ArchivedClassesActivity` | MainActivity |
| `ArchivedClassDetailActivity` | ArchivedClassesActivity |
| `LiveClassesActivity` | MainActivity |
| `LiveClassActivity` | TeacherDashboardActivity |
| `LiveRosterActivity` | LiveClassesActivity |
| `StudentClassFinanceActivity` | StudentProfileActivity |
| `InvoiceActivity` | ClassManagementActivity, MainActivity, ReportActivity, StudentProfileActivity, TeacherDashboardActivity, TransactionManageActivity |
| `TransactionManageActivity` | AuditTrailActivity, MainActivity, TeacherDashboardActivity |
| `DebtorsActivity` | AdminDashboardActivity |
| `DunningActivity` | AdminDashboardActivity, MainActivity |
| `ShareConfigActivity` | MainActivity |
| `ReportActivity` | AuditTrailActivity, MainActivity, TeacherDashboardActivity |
| `ChartActivity` | MainActivity |
| `AuditDashboardActivity` | AdminDashboardActivity, MainActivity |
| `AuditTrailActivity` | AdminDashboardActivity, AuditDashboardActivity |
| `StudentPortalActivity` | LoginActivity |
| `ParentPortalActivity` | LoginActivity |
| `SubmitGradeActivity` | ClassDetailActivity, MainActivity |
| `HomeworkActivity` | — |
| `ExamActivity` | — |
| `CalendarActivity` | — |
| `NotificationCenterActivity` | MainActivity |
| `MessageActivity` | — |
| `SmsActivity` | MainActivity |
| `CrmLeadsActivity` | MainActivity |
| `SettingsActivity` | MainActivity |
| `InstituteSettingsActivity` | MainActivity, SettingsActivity |
| `DesignSystemActivity` | SettingsActivity |

## چیدمان‌های مکمل (67 فایل)

ردیف‌ها، پنجره‌های XML، وضعیت‌های مشترک و سربرگ کشو؛ «—» یعنی رفرنس مستقیم در Kotlin یا XML پیدا نشد.

| چیدمان | ارجاع از |
|---|---|
| [`dialog_archive_restore.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_archive_restore.xml) | ArchivedClassDetailActivity.kt |
| [`dialog_audit_diff.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_audit_diff.xml) | AuditTrailActivity.kt |
| [`dialog_calendar_conflict.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_calendar_conflict.xml) | CalendarActivity.kt |
| [`dialog_crm_lead.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_crm_lead.xml) | CrmLeadsActivity.kt |
| [`dialog_crm_lead.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_crm_lead.xml) | CrmLeadsActivity.kt |
| [`dialog_crm_lead.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_crm_lead.xml) | CrmLeadsActivity.kt |
| [`dialog_change_mobile.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_change_mobile.xml) | SettingsActivity.kt |
| [`dialog_change_password.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_change_password.xml) | SettingsActivity.kt |
| [`dialog_change_teacher_rate.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_change_teacher_rate.xml) | ClassDetailActivity.kt |
| [`dialog_create_installment.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_create_installment.xml) | StudentProfileActivity.kt |
| [`dialog_invoice_review.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_invoice_review.xml) | InvoiceActivity.kt |
| [`dialog_ip_input.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_ip_input.xml) | ClassDetailActivity.kt, LoginActivity.kt, TransactionManageActivity.kt |
| [`dialog_past_session_actions.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_past_session_actions.xml) | PastSessionDialogs.kt |
| [`dialog_past_session_input.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_past_session_input.xml) | PastSessionDialogs.kt |
| [`dialog_pending_rejection.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_pending_rejection.xml) | PendingClassesActivity.kt |
| [`dialog_remittance_success.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_remittance_success.xml) | AttendanceActivity.kt, InvoiceActivity.kt, TeacherProfileActivity.kt |
| [`dialog_search_student.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_search_student.xml) | ClassSetupActivity.kt |
| [`dialog_settlement_adjustment.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_settlement_adjustment.xml) | TeacherProfileActivity.kt |
| [`dialog_transaction_amount.xml`](../../KharazmiAdmin/app/src/main/res/layout/dialog_transaction_amount.xml) | TransactionManageActivity.kt |
| [`item_admin_session_history.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_admin_session_history.xml) | AdminSessionHistoryActivity.kt |
| [`item_archive_tile.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_archive_tile.xml) | ArchivedClassDetailActivity.kt |
| [`item_archived_class.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_archived_class.xml) | ArchivedClassesActivity.kt |
| [`item_archived_student.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_archived_student.xml) | ArchivedClassDetailActivity.kt |
| [`item_attendance.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_attendance.xml) | AttendanceActivity.kt |
| [`item_audit_alert.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_audit_alert.xml) | AuditDashboardActivity.kt |
| [`item_portal_child.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_portal_child.xml) | ParentPortalActivity.kt |
| [`item_audit_diff.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_audit_diff.xml) | AuditTrailActivity.kt |
| [`item_audit_trail_log.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_audit_trail_log.xml) | AuditTrailActivity.kt |
| [`item_calendar_event.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_calendar_event.xml) | CalendarActivity.kt |
| [`item_exam_entry.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_exam_entry.xml) | ExamActivity.kt |
| [`item_chat_message.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_chat_message.xml) | MessageActivity.kt |
| [`item_class_finance_transaction.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_class_finance_transaction.xml) | StudentClassFinanceActivity.kt |
| [`item_class_row.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_class_row.xml) | ClassManagementActivity.kt, TeacherDashboardActivity.kt |
| [`item_class_setup_student.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_class_setup_student.xml) | ClassSetupActivity.kt |
| [`item_class_student.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_class_student.xml) | ClassDetailActivity.kt |
| [`item_communication_history.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_communication_history.xml) | CommunicationHistory.kt |
| [`item_conversation.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_conversation.xml) | MessageActivity.kt |
| [`item_dashboard_critical.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_dashboard_critical.xml) | AdminDashboardActivity.kt |
| [`item_debtor.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_debtor.xml) | DebtorsActivity.kt |
| [`item_deletion_request.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_deletion_request.xml) | DeletionRequestsActivity.kt |
| [`item_dunning_draft.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_dunning_draft.xml) | DunningActivity.kt |
| [`item_homework.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_homework.xml) | HomeworkActivity.kt |
| [`item_installment.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_installment.xml) | StudentProfileActivity.kt |
| [`item_lead.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_lead.xml) | CrmLeadsActivity.kt |
| [`item_live_class.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_live_class.xml) | LiveClassesActivity.kt |
| [`item_live_class_student.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_live_class_student.xml) | LiveClassActivity.kt |
| [`item_live_roster.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_live_roster.xml) | LiveRosterActivity.kt |
| [`item_notification.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_notification.xml) | NotificationCenterActivity.kt |
| [`item_parent_contact.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_parent_contact.xml) | ParentContactsActivity.kt |
| [`item_pending.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_pending.xml) | PendingTeachersActivity.kt |
| [`item_pending_class.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_pending_class.xml) | PendingClassesActivity.kt |
| [`item_pending_settlement_session.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_pending_settlement_session.xml) | TeacherProfileActivity.kt |
| [`item_person_row.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_person_row.xml) | PersonListActivity.kt |
| [`item_remittance_receipt.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_remittance_receipt.xml) | InvoiceActivity.kt, dialog_remittance_success.xml |
| [`item_room.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_room.xml) | CalendarActivity.kt |
| [`item_session_history.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_session_history.xml) | SessionHistoryActivity.kt |
| [`item_settlement_history.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_settlement_history.xml) | TeacherProfileActivity.kt |
| [`item_skeleton_row.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_skeleton_row.xml) | layout_loading.xml |
| [`item_sms.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_sms.xml) | SmsActivity.kt |
| [`item_submission.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_submission.xml) | HomeworkActivity.kt |
| [`item_teacher_class.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_teacher_class.xml) | TeacherProfileActivity.kt |
| [`item_teacher_improved.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_teacher_improved.xml) | PersonListActivity.kt |
| [`item_timeline_event.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_timeline_event.xml) | TimelineAdapter.kt |
| [`item_transaction_admin.xml`](../../KharazmiAdmin/app/src/main/res/layout/item_transaction_admin.xml) | TransactionManageActivity.kt |
| [`layout_empty.xml`](../../KharazmiAdmin/app/src/main/res/layout/layout_empty.xml) | activity_design_system.xml |
| [`layout_loading.xml`](../../KharazmiAdmin/app/src/main/res/layout/layout_loading.xml) | CachedApiCall.kt |
| [`layout_people_load_state.xml`](../../KharazmiAdmin/app/src/main/res/layout/layout_people_load_state.xml) | activity_debtors.xml, activity_edit_student.xml, activity_edit_teacher.xml, activity_invoice.xml, activity_parent_contacts.xml, activity_pending_teachers.xml, activity_person_list.xml, activity_share_config.xml, activity_student_class_finance.xml, activity_student_profile.xml, activity_teacher_credentials.xml, activity_teacher_profile.xml |
| [`nav_header.xml`](../../KharazmiAdmin/app/src/main/res/layout/nav_header.xml) | activity_main.xml |
| [`row_people_archive.xml`](../../KharazmiAdmin/app/src/main/res/layout/row_people_archive.xml) | PeopleArchiveActivity.kt |

## پنجره‌ها و منوهای ساخته‌شده در Kotlin

هر ردیف یک محل ساخت دیالوگ عمومی (`redesignAlertDialog`)، انتخاب تاریخ جلالی (`redesignPersianDatePicker`)، یا پنجرهٔ شناور است. بعضی دیالوگ‌ها عنوان پویا دارند، تکرار می‌شوند یا فقط برای حالت خطا هستند. این‌ها شمار صفحات یا حتی تعداد پنجره‌های یکتای قابل مشاهده نیستند.

| فایل و خط | زمینهٔ کد | نوع | عنوان صریح در ساخت دیالوگ، اگر موجود |
|---|---|---|---|
| [`AddClassActivity.kt:72`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AddClassActivity.kt#L72) | `setupColorPicker` | `redesignAlertDialog` | `aclass_color_title` |
| [`AddClassActivity.kt:175`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AddClassActivity.kt#L175) | `executeSubmit` | `redesignAlertDialog` | `aclass_conflict_title` |
| [`AdminSessionHistoryActivity.kt:165`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AdminSessionHistoryActivity.kt#L165) | `reopenSession` | `redesignAlertDialog` | `redesign_admin_history_reopen` |
| [`ArchivedClassDetailActivity.kt:353`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ArchivedClassDetailActivity.kt#L353) | `confirmRestoreArchivedClass` | `redesignAlertDialog` | — |
| [`ArchivedClassDetailActivity.kt:387`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ArchivedClassDetailActivity.kt#L387) | `restoreArchivedClass` | `redesignAlertDialog` | `main_trash_restore_warnings_title` |
| [`ArchivedClassesActivity.kt:213`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ArchivedClassesActivity.kt#L213) | `pickDate` | `redesignPersianDatePicker` | — |
| [`AttendanceActivity.kt:567`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AttendanceActivity.kt#L567) | `showClassPickerDialog` | `redesignAlertDialog` | `attendance_select_class_title` |
| [`AttendanceActivity.kt:597`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AttendanceActivity.kt#L597) | `showClassPickerDialog` | `redesignAlertDialog` | `attendance_select_class_title` |
| [`AttendanceActivity.kt:624`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AttendanceActivity.kt#L624) | `promptConfirmSession` | `redesignAlertDialog` | — |
| [`AttendanceActivity.kt:850`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AttendanceActivity.kt#L850) | `showAttendancePrintDialog` | `redesignAlertDialog` | — |
| [`AuditDashboardActivity.kt:119`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AuditDashboardActivity.kt#L119) | `showAlert` | `redesignAlertDialog` | بر اساس نوع هشدار |
| [`AuditTrailActivity.kt:205`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AuditTrailActivity.kt#L205) | `pickDate` | `redesignPersianDatePicker` | — |
| [`AuditTrailActivity.kt:426`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/AuditTrailActivity.kt#L426) | `showDiffDialog` | `redesignAlertDialog` | `audit_trail_dialog_title` |
| [`BaseActivity.kt:18`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/BaseActivity.kt#L18) | `onResume` | `redesignAlertDialog` | `bact_sess_title` |
| [`CalendarActivity.kt:118`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CalendarActivity.kt#L118) | `pickDate` | `redesignPersianDatePicker` | انتخاب روز جلالی |
| [`CalendarActivity.kt:170`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CalendarActivity.kt#L170) | `showEvent` | `redesignAlertDialog` | عنوان رویداد |
| [`CalendarActivity.kt:242`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CalendarActivity.kt#L242) | `showConflictCheckDialog` | `redesignAlertDialog` | cal_conflict_title |
| [`CalendarActivity.kt:274`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CalendarActivity.kt#L274) | `checkConflictsOnServer` | `redesignAlertDialog` | نتیجهٔ بررسی تداخل |
| [`ChartActivity.kt:306`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ChartActivity.kt#L306) | `showChartValues` | `redesignAlertDialog` | redesign_chart_show_values |
| [`ClassDetailActivity.kt:356`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt#L356) | `showEditClassInfoDialog` | `redesignAlertDialog` | `cdetail_edit_title` |
| [`ClassDetailActivity.kt:410`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt#L410) | `showTeacherRateEditor` | `redesignAlertDialog` | `class_rate_title` |
| [`ClassDetailActivity.kt:471`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt#L471) | `pickSessionForRateCorrection` | `redesignAlertDialog` | `class_rate_correct_at_saved_rate` |
| [`ClassDetailActivity.kt:528`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt#L528) | `previewTeacherRateCorrection` | `redesignAlertDialog` | `class_rate_preview_title` |
| [`ClassDetailActivity.kt:638`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt#L638) | `showDeleteClassDialog` | `redesignAlertDialog` | `cdetail_del_title` |
| [`ClassDetailActivity.kt:692`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt#L692) | `performDeleteClass` | `redesignAlertDialog` | `cdetail_del_money_title` |
| [`ClassDetailActivity.kt:975`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassDetailActivity.kt#L975) | `showStudentAttendanceHistoryDialog` | `redesignAlertDialog` | `cdetail_att_title` |
| [`ClassManagementActivity.kt:169`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassManagementActivity.kt#L169) | `showBulkSuspendConfirmationDialog` | `redesignAlertDialog` | `cmgmt_bulk_title` |
| [`ClassSetupActivity.kt:106`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassSetupActivity.kt#L106) | `finalizeClassFlow` | `redesignAlertDialog` | `csetup_empty_title` |
| [`ClassSetupActivity.kt:114`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassSetupActivity.kt#L114) | `finalizeClassFlow` | `redesignAlertDialog` | `csetup_confirm_title` |
| [`ClassSetupActivity.kt:156`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassSetupActivity.kt#L156) | `showClassSummaryPage` | `redesignAlertDialog` | `csetup_sum_title` |
| [`ClassSetupActivity.kt:169`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassSetupActivity.kt#L169) | `showClassSummaryPage` | `redesignAlertDialog` | `csetup_sent_title` |
| [`ClassSetupActivity.kt:206`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassSetupActivity.kt#L206) | `showAddDialog` | `redesignAlertDialog` | — |
| [`ClassSetupActivity.kt:436`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ClassSetupActivity.kt#L436) | `promptRemoveStudent` | `redesignAlertDialog` | `csetup_del_title` |
| [`CrmLeadsActivity.kt:115`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CrmLeadsActivity.kt#L115) | `showAddDialog` | `redesignAlertDialog` | redesign_crm_add |
| [`CrmLeadsActivity.kt:139`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CrmLeadsActivity.kt#L139) | `showFilter` | `redesignAlertDialog` | redesign_crm_filter |
| [`CrmLeadsActivity.kt:194`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CrmLeadsActivity.kt#L194) | `reviewFollowUp` | `redesignAlertDialog` | redesign_crm_review_follow |
| [`CrmLeadsActivity.kt:208`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/CrmLeadsActivity.kt#L208) | `reviewConversion` | `redesignAlertDialog` | crm_conv_title |
| [`DebtorsActivity.kt:173`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DebtorsActivity.kt#L173) | `showBreakdown` | `redesignAlertDialog` | `redesign_debtors_details` |
| [`DeletionRequestsActivity.kt:115`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DeletionRequestsActivity.kt#L115) | `showApproveDialog` | `redesignAlertDialog` | `delreq_ok_title` |
| [`DeletionRequestsActivity.kt:124`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DeletionRequestsActivity.kt#L124) | `showRejectDialog` | `redesignAlertDialog` | `delreq_no_title` |
| [`DeletionRequestsActivity.kt:169`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DeletionRequestsActivity.kt#L169) | `showSnapshotDialog` | `redesignAlertDialog` | `delreq_det_title` |
| [`DesignSystemActivity.kt:41`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DesignSystemActivity.kt#L41) | `onCreate` | `redesignAlertDialog` | redesign_catalog_dialog |
| [`DesignSystemActivity.kt:62`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DesignSystemActivity.kt#L62) | `chooseTheme` | `redesignAlertDialog` | redesign_catalog_theme_title |
| [`DesignSystemActivity.kt:72`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DesignSystemActivity.kt#L72) | `chooseSampleState` | `redesignAlertDialog` | redesign_catalog_states |
| [`DunningActivity.kt:140`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/DunningActivity.kt#L140) | `reviewSelected` | `redesignAlertDialog` | `redesign_dunning_review_title` |
| [`EditStudentActivity.kt:77`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/EditStudentActivity.kt#L77) | `onCreate` | `redesignPersianDatePicker` | — |
| [`EditStudentActivity.kt:306`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/EditStudentActivity.kt#L306) | `confirmAndSaveChanges` | `redesignAlertDialog` | `estudent_save_title` |
| [`EditStudentActivity.kt:378`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/EditStudentActivity.kt#L378) | `showSummaryDialog` | `redesignAlertDialog` | `estudent_saved_title` |
| [`EditStudentActivity.kt:418`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/EditStudentActivity.kt#L418) | `confirmCancelOperation` | `redesignAlertDialog` | `estudent_cancel_title` |
| [`EditTeacherActivity.kt:187`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/EditTeacherActivity.kt#L187) | `saveChanges` | `redesignAlertDialog` | `etchr_conflict_title` |
| [`ExamActivity.kt:143`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ExamActivity.kt#L143) | `onCreate` | `redesignAlertDialog` | redesign_exam_exit_title |
| [`ExamActivity.kt:189`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ExamActivity.kt#L189) | `showExamEntry` | `redesignAlertDialog` | عنوان آزمون |
| [`ExamActivity.kt:275`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ExamActivity.kt#L275) | `reviewExam` | `redesignAlertDialog` | redesign_exam_review |
| [`ExamActivity.kt:303`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ExamActivity.kt#L303) | `submitAllAnswersToServer` | `redesignAlertDialog` | exam_done_title |
| [`ExamActivity.kt:356`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ExamActivity.kt#L356) | `showReportCard` | `redesignAlertDialog` | redesign_exam_report_title |
| [`HomeworkActivity.kt:230`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/HomeworkActivity.kt#L230) | `reviewFile` | `redesignAlertDialog` | redesign_hw_review_title |
| [`InstituteSettingsActivity.kt:124`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InstituteSettingsActivity.kt#L124) | `reviewSettings` | `redesignAlertDialog` | redesign_institute_review |
| [`InstituteSettingsActivity.kt:151`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InstituteSettingsActivity.kt#L151) | `showImageSelectDialog` | `redesignAlertDialog` | iset_logo_title |
| [`InstituteSettingsActivity.kt:246`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InstituteSettingsActivity.kt#L246) | `reviewLogo` | `redesignAlertDialog` | iset_logo_title |
| [`InvoiceActivity.kt:380`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InvoiceActivity.kt#L380) | `fetchStudentClasses` | `redesignAlertDialog` | `invoice_pick_class` |
| [`InvoiceActivity.kt:525`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InvoiceActivity.kt#L525) | `showClassStudentsDialog` | `redesignAlertDialog` | `invoice_pick_student` |
| [`InvoiceActivity.kt:744`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InvoiceActivity.kt#L744) | `showPaymentConfirmation` | `redesignAlertDialog` | `invoice_confirm_title` |
| [`InvoiceActivity.kt:826`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InvoiceActivity.kt#L826) | `showEnrollmentPickerDialog` | `redesignAlertDialog` | `invoice_pick_class` |
| [`InvoiceActivity.kt:955`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/InvoiceActivity.kt#L955) | `showRemittanceSuccessDialog` | `redesignAlertDialog` | — |
| [`LiveClassActivity.kt:287`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/LiveClassActivity.kt#L287) | `promptCancelLive` | `redesignAlertDialog` | `lcls_cancel_title` |
| [`LiveClassActivity.kt:327`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/LiveClassActivity.kt#L327) | `promptEndLive` | `redesignAlertDialog` | `lcls_end_title` |
| [`LoginActivity.kt:200`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/LoginActivity.kt#L200) | `showIpDialog` | `redesignAlertDialog` | `login_server_title` |
| [`MainActivity.kt:500`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MainActivity.kt#L500) | `showInstallmentAlerts` | `redesignAlertDialog` | `main_title_overdue_inst` |
| [`MainActivity.kt:520`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MainActivity.kt#L520) | `showTeacherSettlementAlerts` | `redesignAlertDialog` | `main_title_teacher_settle` |
| [`MainActivity.kt:546`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MainActivity.kt#L546) | `showLateClassDetails` | `redesignAlertDialog` | `main_title_late` |
| [`MainActivity.kt:585`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MainActivity.kt#L585) | `showManagementAccordionDialog` | `redesignAlertDialog` | `main_menu_title` |
| [`MainActivity.kt:633`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MainActivity.kt#L633) | `showRegisterDialog` | `redesignAlertDialog` | `main_reg_title` |
| [`MessageActivity.kt:205`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MessageActivity.kt#L205) | `reviewBroadcast` | `redesignAlertDialog` | redesign_msg_broadcast_review |
| [`MessageActivity.kt:220`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MessageActivity.kt#L220) | `chooseRecipientRole` | `redesignAlertDialog` | redesign_msg_recipient |
| [`MessageActivity.kt:236`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MessageActivity.kt#L236) | `loadRecipients` | `redesignAlertDialog` | نقش گیرنده |
| [`MessageActivity.kt:246`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/MessageActivity.kt#L246) | `reviewConversation` | `redesignAlertDialog` | redesign_msg_new |
| [`NotificationCenterActivity.kt:72`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/NotificationCenterActivity.kt#L72) | `onCreate` | `redesignAlertDialog` | notif_readall_title |
| [`NotificationCenterActivity.kt:162`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/NotificationCenterActivity.kt#L162) | `showNotificationDetailDialog` | `redesignAlertDialog` | عنوان اعلان |
| [`NotificationCenterActivity.kt:172`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/NotificationCenterActivity.kt#L172) | `showFilterDialog` | `redesignAlertDialog` | notif_filter_title |
| [`PastSessionDialogs.kt:23`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PastSessionDialogs.kt#L23) | `show` | `redesignAlertDialog` | `main_edit_session_title` |
| [`PastSessionDialogs.kt:69`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PastSessionDialogs.kt#L69) | `input` | `redesignAlertDialog` | — |
| [`PastSessionDialogs.kt:90`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PastSessionDialogs.kt#L90) | `showStudents` | `redesignAlertDialog` | `session_search_pick_student` |
| [`PastSessionDialogs.kt:114`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PastSessionDialogs.kt#L114) | `showSessions` | `redesignAlertDialog` | — |
| [`PastSessionDialogs.kt:125`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PastSessionDialogs.kt#L125) | `showActions` | `redesignAlertDialog` | `session_search_actions` |
| [`PendingClassDetailActivity.kt:51`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingClassDetailActivity.kt#L51) | `onCreate` | `redesignAlertDialog` | `redesign_pending_approve_detail` |
| [`PendingClassDetailActivity.kt:92`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingClassDetailActivity.kt#L92) | `approveClass` | `redesignAlertDialog` | `pclsdet_warn_title` |
| [`PendingClassesActivity.kt:93`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingClassesActivity.kt#L93) | `confirmUnscheduled` | `redesignAlertDialog` | `pcls_unscheduled_title` |
| [`PendingClassesActivity.kt:130`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingClassesActivity.kt#L130) | `showRejectionForm` | `redesignAlertDialog` | — |
| [`PendingTeachersActivity.kt:91`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PendingTeachersActivity.kt#L91) | `confirmDecision` | `redesignAlertDialog` | تأیید درخواست / رد درخواست |
| [`PeopleArchiveActivity.kt:109`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PeopleArchiveActivity.kt#L109) | `showActions` | `redesignAlertDialog` | — |
| [`PeopleArchiveActivity.kt:117`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PeopleArchiveActivity.kt#L117) | `showConfirmation` | `redesignAlertDialog` | — |
| [`ReceiptPdfAction.kt:118`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ReceiptPdfAction.kt#L118) | `openInApp` | `redesignAlertDialog` | `receipt_pdf_preview` |
| [`PortalDetails.kt:66`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/PortalDetails.kt#L66) | `showPortalDetails` | `redesignAlertDialog` | عنوان بخش؛ ۷ حالت مشترک هر دو پرتال |
| [`ReportActivity.kt:348`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ReportActivity.kt#L348) | `exportFinancialReport` | `redesignAlertDialog` | `redesign_report_export` |
| [`ReportActivity.kt:506`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ReportActivity.kt#L506) | `showMultipleStudentsDialog` | `redesignAlertDialog` | `rpt_pick_title` |
| [`ReportActivity.kt:557`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ReportActivity.kt#L557) | `fetchStudentStatement` | `redesignAlertDialog` | `redesign_report_pick_teacher` |
| [`ReportActivity.kt:608`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ReportActivity.kt#L608) | `openSelected` | `redesignAlertDialog` | — |
| [`SessionDeletionDialogs.kt:30`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SessionDeletionDialogs.kt#L30) | `pickSession` | `redesignAlertDialog` | `session_delete_picker` |
| [`SessionDeletionDialogs.kt:46`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SessionDeletionDialogs.kt#L46) | `confirmSession` | `redesignAlertDialog` | — |
| [`SessionDeletionDialogs.kt:77`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SessionDeletionDialogs.kt#L77) | `pickPendingRequest` | `redesignAlertDialog` | `session_delete_requests` |
| [`SessionDeletionDialogs.kt:80`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SessionDeletionDialogs.kt#L80) | `pickPendingRequest` | `redesignAlertDialog` | `session_delete_requests` |
| [`SettingsActivity.kt:39`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SettingsActivity.kt#L39) | `onCreate` | `redesignAlertDialog` | set_about_title |
| [`SettingsActivity.kt:52`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SettingsActivity.kt#L52) | `confirmLogout` | `redesignAlertDialog` | set_logout_title |
| [`SettingsActivity.kt:86`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SettingsActivity.kt#L86) | `showAccountForm` | `redesignAlertDialog` | فرم تغییر رمز یا شماره |
| [`ShareConfigActivity.kt:90`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/ShareConfigActivity.kt#L90) | `reviewChanges` | `redesignAlertDialog` | `redesign_share_review_title` |
| [`SmsActivity.kt:97`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SmsActivity.kt#L97) | `reviewSms` | `redesignAlertDialog` | redesign_sms_review |
| [`StudentProfileActivity.kt:360`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentProfileActivity.kt#L360) | `launchInvoiceActivity` | `redesignAlertDialog` | `invoice_pick_class` |
| [`StudentProfileActivity.kt:652`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentProfileActivity.kt#L652) | `showDeleteConfirmation` | `redesignAlertDialog` | `profile_delete_title` |
| [`StudentProfileActivity.kt:731`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentProfileActivity.kt#L731) | `showImageSelectDialog` | `redesignAlertDialog` | `profile_photo_title` |
| [`StudentProfileActivity.kt:906`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentProfileActivity.kt#L906) | `confirmAndPayInstallment` | `redesignAlertDialog` | `installment_pay_title` |
| [`StudentProfileActivity.kt:942`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentProfileActivity.kt#L942) | `confirmAndRemindInstallment` | `redesignAlertDialog` | `installment_remind_title` |
| [`StudentProfileActivity.kt:995`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentProfileActivity.kt#L995) | `showCreateInstallmentDialog` | `redesignAlertDialog` | `installment_create_title` |
| [`SubmitGradeActivity.kt:74`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/SubmitGradeActivity.kt#L74) | `onCreate` | `redesignAlertDialog` | redesign_grade_review |
| [`StudentRegisterActivity.kt:203`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/StudentRegisterActivity.kt#L203) | `setupDatePicker` | `redesignPersianDatePicker` | — |
| [`TeacherCredentialsActivity.kt:212`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherCredentialsActivity.kt#L212) | `setupButtons` | `redesignAlertDialog` | `tcred_confirm_title` |
| [`TeacherCredentialsActivity.kt:225`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherCredentialsActivity.kt#L225) | `setupButtons` | `redesignAlertDialog` | `redesign_credentials_reset_title` |
| [`TeacherCredentialsActivity.kt:267`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherCredentialsActivity.kt#L267) | `resetPassword` | `redesignAlertDialog` | `tcred_pwd_ok_title` |
| [`TeacherDashboardActivity.kt:109`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherDashboardActivity.kt#L109) | `onCreate` | `redesignAlertDialog` | `tdash_att_title` |
| [`TeacherDashboardActivity.kt:184`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherDashboardActivity.kt#L184) | `showPendingApprovalDialog` | `redesignAlertDialog` | — |
| [`TeacherDashboardActivity.kt:378`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherDashboardActivity.kt#L378) | `chooseClassToStart` | `redesignAlertDialog` | `tdash_pick_live` |
| [`TeacherDashboardActivity.kt:416`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherDashboardActivity.kt#L416) | `showIncompleteClassesDialog` | `redesignAlertDialog` | `tdash_partial_title` |
| [`TeacherProfileActivity.kt:435`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherProfileActivity.kt#L435) | `reverseSettlement` | `redesignAlertDialog` | — |
| [`TeacherProfileActivity.kt:460`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherProfileActivity.kt#L460) | `editSettlement` | `redesignAlertDialog` | `redesign_settlement_adjustment_title` |
| [`TeacherProfileActivity.kt:508`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherProfileActivity.kt#L508) | `showSettlementConfirmationDialog` | `redesignAlertDialog` | `tprof_settle_title` |
| [`TeacherProfileActivity.kt:561`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherProfileActivity.kt#L561) | `performSettlement` | `redesignAlertDialog` | — |
| [`TeacherProfileActivity.kt:663`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherProfileActivity.kt#L663) | `deleteTeacher` | `redesignAlertDialog` | `tprof_del_title` |
| [`TeacherProfileActivity.kt:693`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherProfileActivity.kt#L693) | `performDeleteTeacher` | `redesignAlertDialog` | `tprof_del_failed_title` |
| [`TeacherRegisterActivity.kt:58`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherRegisterActivity.kt#L58) | `onCreate` | `redesignPersianDatePicker` | — |
| [`TeacherRegisterActivity.kt:262`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherRegisterActivity.kt#L262) | `showConfirmationDialog` | `redesignAlertDialog` | `treg_review_title` |
| [`TeacherRegisterActivity.kt:325`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherRegisterActivity.kt#L325) | `submitTeacher` | `redesignAlertDialog` | `treg_success_title` |
| [`TeacherShareAbsenceDialog.kt:22`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TeacherShareAbsenceDialog.kt#L22) | `showTeacherShareAbsences` | `redesignAlertDialog` | `teacher_share_absences_title` |
| [`TransactionManageActivity.kt:258`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TransactionManageActivity.kt#L258) | `onBindViewHolder` | `redesignAlertDialog` | برگشت حواله / حذف تراکنش |
| [`TransactionManageActivity.kt:333`](../../KharazmiAdmin/app/src/main/java/com/example/kharazmiadmin/TransactionManageActivity.kt#L333) | `showEditDialog` | `redesignAlertDialog` | `txn_edit_title` |

تعداد محل‌های ساخت ثبت‌شده: **133**. منوهای XML مانند `drawer_menu.xml` و حالت‌های درون‌صفحه‌ای جدا از این شمار هستند.


## چیدمان‌های میزبان فهرست کشویی

| چیدمان | شناسهٔ ورودی | نوع |
|---|---|---|
| `activity_add_class.xml` | `acTeacher` | `AutoCompleteTextView` |
| `activity_add_class.xml` | `acGrade` | `AutoCompleteTextView` |
| `activity_add_class.xml` | `acEduType` | `AutoCompleteTextView` |
| `activity_audit_trail.xml` | `spAuditEntityType` | `Spinner` |
| `activity_audit_trail.xml` | `spAuditAction` | `Spinner` |
| `activity_report.xml` | `acTeacherFilter` | `AutoCompleteTextView` |
| `activity_report.xml` | `acMonthFilter` | `AutoCompleteTextView` |
| `activity_report.xml` | `acYearFilter` | `AutoCompleteTextView` |
| `activity_sms.xml` | `acTarget` | `AutoCompleteTextView` |
| `activity_student_register.xml` | `acGender` | `AutoCompleteTextView` |
| `activity_student_register.xml` | `acStudyStatus` | `AutoCompleteTextView` |
| `activity_student_register.xml` | `acChooseClass` | `AutoCompleteTextView` |
| `activity_student_register.xml` | `acRegDiscountType` | `AutoCompleteTextView` |
| `activity_teacher_register.xml` | `acTMarital` | `AutoCompleteTextView` |
| `activity_teacher_register.xml` | `acTGender` | `AutoCompleteTextView` |
| `activity_teacher_register.xml` | `acTEmployment` | `AutoCompleteTextView` |
| `dialog_create_installment.xml` | `actvInstallmentCourse` | `MaterialAutoCompleteTextView` |
