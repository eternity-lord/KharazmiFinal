package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.text.BidiFormatter
import androidx.core.text.TextDirectionHeuristicsCompat
import androidx.core.view.ViewCompat
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.http.GET
import retrofit2.http.Path

// 1. Updated Data Model
data class TeacherClassItem(
    val id: Int,
    val title: String? = "",
    val code: String? = "",
    val grade_level: String? = "",
    val is_admin_approved: Boolean = false,
    val is_suspended: Boolean = false,
    val students_preview: List<String>? = null, // New field added
    val bg_color: String? = "#FFFFFF",
    val total_debt: Long = 0,
    val debt_to_teacher: Long = 0,
    val debt_to_institute: Long = 0,
    val unpaid_sessions: Int? = null,
    val sessions_billed: Int? = null,
    val session_count: Int? = null,
    val teacher_name: String? = null,
    val unpaid_class_sessions: Int? = null
)

data class TeacherPendingClassItem(
    val id: Int, val title: String? = null, val code: String? = null,
    val days_of_week: String? = null, val class_time: String? = null,
    val capacity: Int? = null, val status: String? = null,
    val rejection_reason: String? = null, val pending_since: String? = null
)

interface TeacherPanelApi {
    @GET("teachers/{id}/classes")
    suspend fun getMyClasses(@Path("id") id: Int): List<TeacherClassItem>

    @GET("teachers/{id}/incomplete_classes")
    suspend fun getTeacherIncompleteClasses(@Path("id") id: Int): List<TeacherClassItem>

    @GET("teachers/{teacher_id}/pending_classes")
    suspend fun getPendingClasses(@Path("teacher_id") teacherId: Int): List<TeacherPendingClassItem>
}


private const val STATE_TEACHER_TODAY_EXPANDED = "teacherTodayExpanded"

class TeacherDashboardActivity : BaseActivity() {

    private var teacherId: Int = -1
    private lateinit var api: TeacherPanelApi
    private lateinit var rv: RecyclerView
    private var todaySummaryLoading = false
    private var todayExpanded = false
    private var pendingApprovalItems: List<TeacherPendingClassItem> = emptyList()
    // FIX (گروه۳/آیتم۱۲): پرچم نقش برای آداپتر بنر کلاس‌ها — همان USER_SUB_ROLE موجود.
    private var isAdminUser = false
    private var rateAdvice: TeacherRateAdvice? = null
    private var selfAvatar: ImageView? = null
    private var avatarName = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_teacher_dashboard)
        setTodayExpanded(savedInstanceState?.getBoolean(STATE_TEACHER_TODAY_EXPANDED) == true)
        findViewById<View>(R.id.btnTeacherTodayToggle).setOnClickListener { setTodayExpanded(!todayExpanded) }
        findViewById<View>(R.id.btnTeacherInstituteContact).setOnClickListener { showInstituteContact() }

        teacherId = intent.getIntExtra("TEACHER_ID", -1)
        val teacherName = intent.getStringExtra("TEACHER_NAME") ?: getString(R.string.tdash_colleague)

        findViewById<TextView>(R.id.tvWelcome).text = getString(R.string.tdash_welcome, teacherName)
        fetchPermissionsAndSyncUI()

        // 🎥 کلاس زنده
        setupLiveCard()

        // خروج
        findViewById<ImageView>(R.id.btnLogout).setOnClickListener { control ->
            redesignAlertDialog(this).setTitle(R.string.set_logout_title)
                .setMessage(R.string.redesign_settings_logout_scope)
                .setNegativeButton(R.string.common_cancel, null)
                .setPositiveButton(R.string.redesign_settings_logout) { _, _ -> leaveAccount(control) }
                .show()
        }

        // رفرش دستی
        findViewById<ImageView>(R.id.btnRefresh).setOnClickListener {
            fetchClasses()
            fetchPendingClasses()
            fetchTeacherTodaySummary(forceRefresh = true)
            refreshSelfAvatar()
            Toast.makeText(this, getString(R.string.tdash_updated), Toast.LENGTH_SHORT).show()
        }

        findViewById<View>(R.id.btnTeacherGuide).setOnClickListener {
            startActivity(Intent(this, GuideActivity::class.java))
        }
        val gapButton = findViewById<View>(R.id.btnTeacherGap)
        val gapBadge = findViewById<TextView>(R.id.unreadEntryBadge)
        observeUnreadCount(load = ::loadGapUnread) { gapBadge.showUnreadBadge(it, gapButton) }
        gapButton.setOnClickListener {
            startActivity(Intent(this, MessageActivity::class.java))
        }
        val notifications = findViewById<View>(R.id.btnTeacherNotifications)
        val noticeBadge = findViewById<TextView>(R.id.teacherNotificationBadge)
        observeUnreadCount(load = ::loadNotificationUnread) { noticeBadge.showUnreadBadge(it, notifications) }
        notifications.setOnClickListener {
            startActivity(Intent(this, NotificationCenterActivity::class.java))
        }
        findViewById<View>(R.id.btnTeacherPhoneSms).setOnClickListener {
            startActivity(Intent(this, SmsActivity::class.java))
        }

        // 1. دکمه ثبت نام دانش‌آموز
        findViewById<MaterialCardView>(R.id.cardRegisterStudent).setOnClickListener {
            startActivity(Intent(this, StudentRegisterActivity::class.java))
        }

        // 2. دکمه ثبت کلاس جدید
        findViewById<MaterialCardView>(R.id.cardRegisterClass).setOnClickListener {
            val intent = Intent(this, AddClassActivity::class.java)
            intent.putExtra("AUTO_TEACHER_ID", teacherId)
            intent.putExtra("AUTO_TEACHER_NAME", teacherName)
            startActivity(intent)
        }

        // 3. دکمه حضور و غیاب عمومی
        findViewById<MaterialCardView>(R.id.cardAttendance).setOnClickListener {
            val options = arrayOf(getString(R.string.tdash_opt_new), getString(R.string.tdash_opt_edit))
            redesignAlertDialog(this)
                .setTitle(getString(R.string.tdash_att_title))
                .setItems(options) { _, which ->
                    when (which) {
                        0 -> startActivity(Intent(this, AttendanceClassPickerActivity::class.java))
                        1 -> openPastSessions()
                    }
                }
                .show()
        }

        // ============================================================
        // 4. دکمه ثبت حواله / شهریه (لینک به InvoiceActivity)
        // FIX (گروه۳/آیتم۱۱): این صفحه پنل **معلم** است (LoginActivity فقط با
        // `response.role == "teacher"` اینجا می‌آید و EditStudentActivity.returnToDashboard
        // هم فقط برای `userRole == "teacher"`) و ثبت حواله/وصول پول کار ادمین/منشی است ⇒
        // کارت برای غیر ادمین پنهان می‌شود و listener هم فقط در شاخهٔ ادمین ثبت می‌گردد
        // (دکمهٔ پنهانِ کلیک‌پذیر = راه فرار). همان چک نقش موجود پروژه:
        // `UserCreds` → `USER_SUB_ROLE` (مثل ClassDetailActivity:334) — الگوی جدید نساختیم.
        // ============================================================
        val credsPrefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        val subRole = credsPrefs.getString("USER_SUB_ROLE", "admin") ?: "admin"
        val userRole = credsPrefs.getString("USER_ROLE", "") ?: ""
        // legacy نصب‌هایی که USER_SUB_ROLE ندارند نباید یک معلم را ادمین فرض کنند.
        isAdminUser = subRole == "admin" && userRole != "teacher"
        val rateAdviceButton = findViewById<View>(R.id.btnTeacherRateAdvice)
        if (teacherId > 0 && (subRole == "teacher" || userRole == "teacher")) {
            avatarName = teacherName
            selfAvatar = findViewById<ImageView>(R.id.btnTeacherSelfProfile).apply {
                visibility = View.VISIBLE
                setOnClickListener { startActivity(Intent(this@TeacherDashboardActivity, TeacherSelfProfileActivity::class.java)) }
            }
            rateAdviceButton.visibility = View.VISIBLE
            rateAdvice = TeacherRateAdvice(this, teacherId, rateAdviceButton, savedInstanceState?.getString("rateAdviceVisit"))
        }
        val cardFastInvoice = findViewById<MaterialCardView>(R.id.cardFastInvoice)
        if (!isAdminUser) {
            cardFastInvoice.visibility = android.view.View.GONE
        } else {
            cardFastInvoice.setOnClickListener {
                val intent = Intent(this, InvoiceActivity::class.java)
                startActivity(intent)
            }
        }
        // ============================================================

        findViewById<MaterialCardView>(R.id.cardTeacherRemittances).apply {
            visibility = if (userRole == "teacher" || subRole == "teacher") android.view.View.VISIBLE else android.view.View.GONE
            setOnClickListener { startActivity(Intent(this@TeacherDashboardActivity, TransactionManageActivity::class.java)) }
        }

        // 5. صف کلاس‌های منتظر تأیید: بنر فقط اطلاع‌رسانی نیست و جزئیات وضعیت را باز می‌کند.
        findViewById<MaterialCardView>(R.id.cardPendingApproval).setOnClickListener {
            if (pendingApprovalItems.isEmpty()) fetchPendingClasses()
            else showPendingApprovalDialog()
        }

        // 6. دکمه کلاس‌های ناقص
        findViewById<MaterialCardView>(R.id.cardIncompleteClasses).setOnClickListener {
            showIncompleteClassesDialog()
        }

        // 6. دکمه گزارشات مالی مربی
        findViewById<MaterialCardView>(R.id.cardReports).setOnClickListener {
            val intent = Intent(this, ReportActivity::class.java)
            startActivity(intent)
        }

        // تنظیم لیست
        findViewById<View>(R.id.cardInstituteTariff).setOnClickListener {
            startActivity(Intent(this, InstituteTariffActivity::class.java))
        }
        rv = findViewById(R.id.rvMyClasses)
        rv.layoutManager = LinearLayoutManager(this)

        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(TeacherPanelApi::class.java)

        fetchClasses()
        fetchPendingClasses()
    }

    private fun showPendingApprovalDialog() {
        val rows = pendingApprovalItems.map { item ->
            val status = if (item.status == "rejected") "رد شده" else "در انتظار بررسی آموزشگاه"
            val reason = item.rejection_reason?.takeIf { it.isNotBlank() }?.let { "\nعلت رد: $it" } ?: ""
            "${item.title ?: "کلاس بدون عنوان"} | ${item.days_of_week ?: "روز نامشخص"} ${item.class_time ?: "ساعت نامشخص"}\n$status$reason"
        }.toTypedArray()
        redesignAlertDialog(this)
            .setTitle("کلاس‌های منتظر تأیید شما (${rows.size})")
            .setItems(rows, null)
            .setPositiveButton(getString(R.string.common_ok), null)
            .show()
    }

    private fun fetchPendingClasses() {
        if (teacherId == -1) return
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val pending_classes = api.getPendingClasses(teacherId)
                withContext(Dispatchers.Main) {
                    pendingApprovalItems = pending_classes
                    val card = findViewById<MaterialCardView>(R.id.cardPendingApproval)
                    val text = findViewById<TextView>(R.id.tvPendingApproval)
                    findViewById<TextView>(R.id.pendingApprovalBadge).showCountBadge(pending_classes.size.toLong(),
                        card, R.string.approval_badge_description)
                    card.visibility = if (pending_classes.isEmpty()) android.view.View.GONE else android.view.View.VISIBLE
                    text.text = pending_classes.joinToString("\n") {
                        val reason = it.rejection_reason?.let { value -> " — رد: $value" } ?: " — در انتظار تأیید"
                        "${it.title ?: "کلاس"}$reason"
                    }
                }
            } catch (error: Exception) {
                if (error is kotlinx.coroutines.CancellationException) throw error
            }
        }
    }

    override fun onResume() {
        super.onResume()
        if (teacherId != -1) {
            fetchClasses()
            fetchPendingClasses()
        }
        setupLiveCard()
        fetchTeacherTodaySummary()
        refreshSelfAvatar()
        // Lifecycle is RESUMED after the callback completes.
        window.decorView.post { if (!isFinishing && !isDestroyed) rateAdvice?.onResume() }
    }

    private fun refreshSelfAvatar() {
        selfAvatar?.let { TeacherAvatar.bind(this, it, teacherId, avatarName) }
    }

    override fun onPause() {
        rateAdvice?.onPause()
        super.onPause()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putBoolean(STATE_TEACHER_TODAY_EXPANDED, todayExpanded)
        outState.putString("rateAdviceVisit", rateAdvice?.checkedVisit)
        super.onSaveInstanceState(outState)
    }

    private fun setTodayExpanded(expanded: Boolean) {
        todayExpanded = expanded
        findViewById<View>(R.id.teacherTodayDetails).isVisible = expanded
        val toggle = findViewById<MaterialButton>(R.id.btnTeacherTodayToggle)
        toggle.setIconResource(if (expanded) R.drawable.ic_today_collapse_24 else R.drawable.ic_today_expand_24)
        ViewCompat.setStateDescription(toggle, getString(
            if (expanded) R.string.ds_main_today_hide else R.string.ds_main_today_show
        ))
    }

    private fun showInstituteContact() {
        val dialog = redesignAlertDialog(this)
            .setTitle(R.string.tdash_institute_contact)
            .setMessage(R.string.message_loading)
            .setPositiveButton(R.string.btn_dismiss, null)
            .show()
        dialog.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
        val request = lifecycleScope.launch {
            try {
                val settings = RetrofitClient.getInstance(this@TeacherDashboardActivity)
                    .create(InstituteSettingsApi::class.java).getSettings()
                if (dialog.isShowing) {
                    val missing = getString(R.string.tdash_contact_not_set)
                    val bidi = BidiFormatter.getInstance(true)
                    fun line(label: Int, raw: String?, phone: Boolean = false): String {
                        val value = raw?.trim()?.takeIf { it.isNotEmpty() }
                        val text = when {
                            value == null -> missing
                            phone -> bidi.unicodeWrap(value, TextDirectionHeuristicsCompat.LTR)
                            else -> bidi.unicodeWrap(value)
                        }
                        return getString(R.string.tdash_contact_line, getString(label), text)
                    }
                    dialog.setMessage(listOf(
                        line(R.string.redesign_institute_phone, settings.phone, phone = true),
                        line(R.string.tdash_manager_name, settings.managerContactName),
                        line(R.string.tdash_manager_phone, settings.managerContactPhone, phone = true),
                        line(R.string.redesign_institute_address, settings.address),
                    ).joinToString("\n\n"))
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                if (dialog.isShowing) dialog.setMessage(getString(R.string.tdash_contact_load_error))
            }
        }
        dialog.setOnDismissListener { request.cancel() }
    }

    private fun leaveAccount(control: View) {
        if (!control.isEnabled) return
        control.isEnabled = false
        lifecycleScope.launch {
            try {
                withTimeoutOrNull(3000) {
                    val activity = this@TeacherDashboardActivity
                    RetrofitClient.getInstance(activity).create(AuthApi::class.java)
                        .logout(PushTokenRegistration.currentToken(activity))
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                // Offline sign-out still ends the local session.
            } finally {
                SecureLoginStore.clearToken(this@TeacherDashboardActivity)
                if (!isDestroyed && !isFinishing) {
                    startActivity(Intent(this@TeacherDashboardActivity, LoginActivity::class.java)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
                    finish()
                }
            }
        }
    }

    private fun fetchTeacherTodaySummary(forceRefresh: Boolean = false) {
        if (teacherId == -1 || todaySummaryLoading) return
        todaySummaryLoading = true

        val todayApi = RetrofitClient.getInstance(this).create(TodaySummaryApi::class.java)
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val summary = TodaySummaryShortCache.getOrFetch(
                    context = this@TeacherDashboardActivity,
                    key = "today_summary_teacher_$teacherId",
                    modelClass = TeacherTodaySummary::class.java,
                    forceRefresh = forceRefresh
                ) {
                    todayApi.getTeacherTodaySummary(teacherId)
                }
                withContext(Dispatchers.Main) {
                    renderTeacherTodaySummary(summary)
                }
            } catch (ignoredError: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (ignoredError is kotlinx.coroutines.CancellationException) throw ignoredError;
                // کش منقضی‌شده‌ی داده‌های زنده عمداً نمایش داده نمی‌شود.
            } finally {
                withContext(Dispatchers.Main) {
                    todaySummaryLoading = false
                }
            }
        }
    }

    private fun renderTeacherTodaySummary(summary: TeacherTodaySummary) {
        findViewById<TextView>(R.id.tvTeacherWeekSessions).text =
            summary.weekSummary.sessionsTaught.toString()
        findViewById<TextView>(R.id.tvTeacherWeekUnsettled).text =
            String.format(java.util.Locale.US, "%,d", summary.weekSummary.unsettledAmount)

        val statusCard = findViewById<MaterialCardView>(R.id.cardTeacherTodayStatus)
        val statusText = findViewById<TextView>(R.id.tvTeacherTodayStatus)
        val actionButton = findViewById<com.google.android.material.button.MaterialButton>(R.id.btnTeacherTodayAction)
        val live = summary.liveClass
        val next = summary.nextClass

        when {
            live != null -> {
                statusCard.visibility = android.view.View.VISIBLE
                statusCard.setCardBackgroundColor(
                    androidx.core.content.ContextCompat.getColor(this, R.color.gaj_error_light)
                )
                statusCard.strokeColor =
                    androidx.core.content.ContextCompat.getColor(this, R.color.gaj_error)
                statusText.setTextColor(
                    androidx.core.content.ContextCompat.getColor(this, R.color.gaj_error)
                )
                statusText.text = getString(R.string.tdash_live_now, live.className, live.elapsedMinutes)
                actionButton.visibility = android.view.View.VISIBLE
                actionButton.text = getString(R.string.tdash_go_attendance)
                actionButton.setOnClickListener { openTodayLiveClass(live) }
            }

            next != null && next.minutesUntil <= 120 -> {
                statusCard.visibility = android.view.View.VISIBLE
                statusCard.setCardBackgroundColor(
                    androidx.core.content.ContextCompat.getColor(this, R.color.gaj_warning_light)
                )
                statusCard.strokeColor =
                    androidx.core.content.ContextCompat.getColor(this, R.color.gaj_warning)
                statusText.setTextColor(
                    androidx.core.content.ContextCompat.getColor(this, R.color.gaj_warning)
                )
                statusText.text = getString(R.string.tdash_next, next.className, next.scheduledTime)
                actionButton.visibility = android.view.View.VISIBLE
                actionButton.text = getString(R.string.tdash_start_class)
                actionButton.setOnClickListener { startUpcomingLiveClass(next) }
            }

            else -> {
                statusCard.visibility = android.view.View.GONE
                actionButton.setOnClickListener(null)
            }
        }
    }

    private fun openTodayLiveClass(live: TeacherTodayLiveClass) {
        val intent = Intent(this, LiveClassActivity::class.java)
        intent.putExtra("TARGET_COURSE_ID", live.courseId)
        intent.putExtra("TARGET_COURSE_NAME", live.className)
        intent.putExtra("LIVE_SESSION_ID", live.liveSessionId)
        intent.putExtra("STARTED_AT_TS", live.startedAtTs ?: System.currentTimeMillis() / 1000)
        startActivity(intent)
    }

    private fun startUpcomingLiveClass(next: TeacherTodayNextClass) {
        // فقط صفحه‌ی آماده‌سازی باز می‌شود؛ شروع واقعی پشت دکمه‌ی «شروع کلاس» است.
        val intent = Intent(this, LiveClassActivity::class.java)
        intent.putExtra("TARGET_COURSE_ID", next.courseId)
        intent.putExtra("TARGET_COURSE_NAME", next.className)
        startActivity(intent)
    }

    // 🎥 کارت «کلاس زنده» معلم: شروع/رزومه جلسه
    private fun setupLiveCard() {
        val liveApi = RetrofitClient.getInstance(this).create(LiveApi::class.java)
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            val cur = try { liveApi.getCurrentLive() } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e; null }
            withContext(Dispatchers.Main) {
                val tvTitle = findViewById<TextView>(R.id.tvLiveButtonTitle)
                val tvSub = findViewById<TextView>(R.id.tvLiveButtonSub)
                val card = findViewById<MaterialCardView>(R.id.cardStartLive)

                card.setOnClickListener {
                    if (cur != null) {
                        openLiveClass(cur)
                    } else {
                        chooseClassToStart()
                    }
                }

                if (cur?.status == PENDING_TEACHER_SHARE) {
                    tvTitle.text = getString(R.string.teacher_share_live_pending)
                    tvSub.text = cur.classTitle
                } else if (cur != null) {
                    tvTitle.text = getString(R.string.tdash_banner_live, cur.classTitle.ifEmpty { getString(R.string.tdash_class_fallback) })
                    tvSub.text = getString(R.string.tdash_banner_back)
                } else {
                    tvTitle.text = getString(R.string.tdash_banner_start)
                    tvSub.text = getString(R.string.tdash_banner_sub)
                }
            }
        }
    }

    private fun openLiveClass(cur: LiveCurrentResponse) {
        val intent = Intent(this, LiveClassActivity::class.java)
        intent.putExtra("TARGET_COURSE_ID", cur.courseId)
        intent.putExtra("TARGET_COURSE_NAME", cur.classTitle)
        intent.putExtra("LIVE_SESSION_ID", cur.liveSessionId)
        intent.putExtra("STARTED_AT_TS", cur.startedAtTs ?: System.currentTimeMillis() / 1000)
        startActivity(intent)
    }

    private fun chooseClassToStart() {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val classes = api.getMyClasses(teacherId)
                val eligible = classes.filter { it.is_admin_approved && !it.is_suspended }
                withContext(Dispatchers.Main) {
                    if (eligible.isEmpty()) {
                        Toast.makeText(this@TeacherDashboardActivity, getString(R.string.tdash_no_class), Toast.LENGTH_LONG).show()
                        return@withContext
                    }
                    val names = eligible.map { "${it.title} (${it.code})" }.toTypedArray()
                    redesignAlertDialog(this@TeacherDashboardActivity)
                        .setTitle(getString(R.string.tdash_pick_live))
                        .setItems(names) { _, which ->
                            val selected = eligible[which]
                            startLive(selected)
                        }
                        .show()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@TeacherDashboardActivity, getString(R.string.tdash_class_error), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun startLive(cls: TeacherClassItem) {
        // ورود به صفحه نباید side effect داشته باشد؛ endpoint فقط از دکمه‌ی شروع آن صفحه صدا زده می‌شود.
        val intent = Intent(this, LiveClassActivity::class.java)
        intent.putExtra("TARGET_COURSE_ID", cls.id)
        intent.putExtra("TARGET_COURSE_NAME", cls.title ?: "")
        startActivity(intent)
    }

    private fun showIncompleteClassesDialog() {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val list = api.getTeacherIncompleteClasses(teacherId)
                withContext(Dispatchers.Main) {
                    if (list.isEmpty()) {
                        Toast.makeText(this@TeacherDashboardActivity, getString(R.string.tdash_no_partial), Toast.LENGTH_SHORT).show()
                        return@withContext
                    }

                    val names = list.map { "${it.title} (${it.code})" }.toTypedArray()
                    redesignAlertDialog(this@TeacherDashboardActivity)
                        .setTitle(getString(R.string.tdash_partial_title))
                        .setItems(names) { _, which ->
                            val selected = list[which]
                            val intent = Intent(this@TeacherDashboardActivity, ClassSetupActivity::class.java)
                            intent.putExtra("CLASS_ID", selected.id)
                            intent.putExtra("CLASS_NAME", selected.title)
                            startActivity(intent)
                        }
                        .setPositiveButton(getString(R.string.btn_dismiss), null)
                        .show()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@TeacherDashboardActivity, getString(R.string.tdash_partial_error), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun openPastSessions() = startActivity(Intent(this, PastSessionsActivity::class.java))

    private fun fetchClasses() {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val list = api.getMyClasses(teacherId)
                withContext(Dispatchers.Main) {
                    if (list.isEmpty()) {
                        // لیست خالی
                    }
                    rv.adapter = TeacherClassAdapter(list, isAdminUser = isAdminUser) { selectedClass ->
                        if (selectedClass.is_suspended) {
                            Toast.makeText(this@TeacherDashboardActivity, getString(R.string.common_class_activate), Toast.LENGTH_LONG).show()
                        } else if (selectedClass.is_admin_approved) {
                            val intent = Intent(this@TeacherDashboardActivity, ClassDetailActivity::class.java)
                            intent.putExtra("CLASS_ID", selectedClass.id)
                            intent.putExtra("CLASS_NAME", selectedClass.title)
                            intent.putExtra("IS_SUSPENDED", selectedClass.is_suspended)
                            startActivity(intent)
                        } else {
                            val intent = Intent(this@TeacherDashboardActivity, ClassSetupActivity::class.java)
                            intent.putExtra("CLASS_ID", selectedClass.id)
                            intent.putExtra("CLASS_NAME", selectedClass.title)
                            intent.putExtra("IS_SUSPENDED", selectedClass.is_suspended)
                            startActivity(intent)
                        }
                    }
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                android.util.Log.e("TeacherDashboardActivity", "fetchClasses failed", e)
            }
        }
    }

    private fun fetchPermissionsAndSyncUI() {
        val retrofit = RetrofitClient.getInstance(this)
        val apiMe = retrofit.create(TeacherMeApi::class.java)
        
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val me = apiMe.getMe()
                val prefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
                prefs.edit().putStringSet("USER_PERMISSIONS", me.permissions.toSet()).apply()
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                android.util.Log.e("TeacherDashboardActivity", "fetchPermissionsAndSyncUI failed", e)
            }
        }
    }
}

// 2. Updated Adapter Logic
class TeacherClassAdapter(
    private val list: List<TeacherClassItem>,
    // FIX (گروه۳/آیتم۱۲): پرچم نقش از Activity می‌آید تا دکمه‌های مدیریتیِ بنر کلاس
    // برای معلم پنهان شود (layout مشترک با ClassManagementActivity دست‌نخورده می‌ماند).
    // نکته: عمداً **قبل از** onClick آمده تا lambda انتهاییِ محل ساخت همان onClick بماند.
    private val isAdminUser: Boolean = false,
    private val onClick: (TeacherClassItem) -> Unit
) : RecyclerView.Adapter<TeacherClassAdapter.VH>() {

    class VH(v: android.view.View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.tvClassTitle)
        val code: TextView = v.findViewById(R.id.tvClassCode)
        val sub: TextView = v.findViewById(R.id.tvTeacherName)
        val grade: TextView = v.findViewById(R.id.chipGradeLevel)
        val sessionCount: TextView = v.findViewById(R.id.chipSessionCount)
        val topStudents: View = v.findViewById(R.id.ll_top_students)
        val topStudentNames: TextView = v.findViewById(R.id.tvTopStudents)
        val status: TextView = v.findViewById(R.id.tvStatus)
        val tvTeacherDebt: TextView = v.findViewById(R.id.tvTeacherDebt)
        val tvInstituteDebt: TextView = v.findViewById(R.id.tvInstituteDebt)
        val llStudentPreview: LinearLayout = v.findViewById(R.id.ll_student_preview) // Added View Binding
        // FIX (گروه۳/آیتم۱۲): این دو در layout پیش‌فرض نمایان‌اند و آداپتر معلم قبلاً
        // هرگز به آن‌ها دست نمی‌زد ⇒ دو دکمهٔ نمایانِ بی‌عملکرد در پنل معلم.
        val tvDebtNote: TextView = v.findViewById(R.id.tvDebtSessionsNote)
        val btnSuspend: android.view.View = v.findViewById(R.id.btnSuspend)
        val btnRegisterInvoice: android.view.View = v.findViewById(R.id.btnRegisterInvoice)
    }

    override fun onCreateViewHolder(parent: android.view.ViewGroup, viewType: Int): VH {
        val v = android.view.LayoutInflater.from(parent.context).inflate(R.layout.item_class_row, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        val classTitle = item.title?.trim().orEmpty()
        val classCode = item.code?.trim().orEmpty()
        holder.title.text = classTitle.ifEmpty { classCode }
        holder.title.visibility = android.view.View.VISIBLE
        holder.code.text = holder.itemView.context.getString(R.string.tdash_code_row, classCode)
        holder.code.visibility = android.view.View.VISIBLE

        // بنر پنل معلم باید تم ثبت‌شدهٔ کلاس را قطعی روی همان کارت بنشاند؛
        // مقدار خالی/نامعتبر فقط به تم پیش‌فرض برمی‌گردد و اسم کلاس حذف نمی‌شود.
        val cardColor = item.bg_color?.trim().takeUnless { it.isNullOrEmpty() } ?: "#FFFFFF"
        try {
            (holder.itemView as? com.google.android.material.card.MaterialCardView)?.setCardBackgroundColor(
                android.graphics.Color.parseColor(cardColor)
            )
        } catch (e: Exception) {
            // FIX: Bug 19 - cancellation is not a network/UI error.
            if (e is kotlinx.coroutines.CancellationException) throw e;
            (holder.itemView as? com.google.android.material.card.MaterialCardView)?.setCardBackgroundColor(
                UiColors.resolve(holder.itemView.context, R.color.gold_bg_elevated)
            )
        }

        if (item.is_suspended) {
            holder.status.text = holder.itemView.context.getString(R.string.tdash_suspended)
            holder.status.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_danger))
            holder.itemView.alpha = 0.5f
        } else if (item.is_admin_approved) {
            holder.status.text = holder.itemView.context.getString(R.string.tdash_active)
            holder.status.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_success))
            holder.itemView.alpha = 1.0f
        } else {
            holder.status.text = holder.itemView.context.getString(R.string.tdash_pending)
            holder.status.setTextColor(UiColors.resolve(holder.itemView.context, R.color.status_warning))
            holder.itemView.alpha = 1.0f
        }
        val context = holder.itemView.context
        val teacherName: String = item.teacher_name?.trim()?.takeIf { it.isNotEmpty() }
            ?: context.getString(R.string.cmgmt_unknown)
        holder.sub.text = context.getString(R.string.cmgmt_teacher_row, teacherName)
        holder.sub.visibility = View.VISIBLE
        holder.grade.text = item.grade_level?.trim().orEmpty()
        holder.grade.visibility = if (holder.grade.text.isNullOrEmpty()) View.GONE else View.VISIBLE
        holder.sessionCount.text = item.session_count?.let { context.getString(R.string.cmgmt_sessions_row, it.toString()) }.orEmpty()
        holder.sessionCount.visibility = if (item.session_count == null) View.GONE else View.VISIBLE

        // اعداد مالی از همان endpoint کلاس‌ها می‌آیند و در بنر معلم هم صریح bind می‌شوند.
        holder.tvTeacherDebt.text = String.format("%,d", item.debt_to_teacher)
        holder.tvInstituteDebt.text = String.format("%,d", item.debt_to_institute)
        ClassBannerNotes.bindDebtNote(
            holder.tvDebtNote, item.unpaid_class_sessions, item.sessions_billed, item.debt_to_teacher, item.debt_to_institute
        )

        // FIX (گروه۳/آیتم۱۲): تعلیق و ثبت حواله از اختیارات ادمین/منشی‌اند؛ در پنل معلم
        // پنهان می‌شوند (listener هم سمت ادمینِ ClassManagementActivity می‌ماند).
        holder.btnSuspend.visibility =
            if (isAdminUser) android.view.View.VISIBLE else android.view.View.GONE
        holder.btnRegisterInvoice.visibility =
            if (isAdminUser) android.view.View.VISIBLE else android.view.View.GONE

        val preview = item.students_preview.orEmpty().take(10)
        holder.topStudents.visibility = if (preview.isEmpty()) View.GONE else View.VISIBLE
        holder.topStudentNames.text = preview.joinToString("\n") { context.getString(R.string.common_bullet_row, it) }
        holder.llStudentPreview.removeAllViews()
        holder.llStudentPreview.visibility = if (preview.isEmpty()) View.VISIBLE else View.GONE
        if (preview.isEmpty()) {
            val emptyLabel = TextView(context)
            emptyLabel.text = context.getString(R.string.tdash_no_students)
            emptyLabel.setTextColor(UiColors.resolve(context, R.color.text_secondary))
            holder.llStudentPreview.addView(emptyLabel)
        }

        holder.itemView.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}
