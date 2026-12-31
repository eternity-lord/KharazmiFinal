package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Color
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.LayoutInflater
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.graphics.ColorUtils
import androidx.core.text.BidiFormatter
import androidx.core.text.TextDirectionHeuristicsCompat
import androidx.core.view.ViewCompat
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.http.Body
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.GET
import retrofit2.http.Path
import retrofit2.http.Query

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
    val unpaid_class_sessions: Int? = null,
    val gender_type: String? = null,
    val student_count: Int? = null
)

data class TeacherPendingClassItem(
    val id: Int, val title: String? = null, val code: String? = null,
    val days_of_week: String? = null, val class_time: String? = null,
    val capacity: Int? = null, val status: String? = null,
    val rejection_reason: String? = null, val pending_since: String? = null
)

data class TeacherDirectorySearch(val q: String)
data class TeacherDirectoryStudent(val full_name: String, val guardian_name: String?, val phone: String?)
data class TeacherRemittanceInput(val enrollment_id: Int, val amount: Long, val payment_method: String,
    val description: String, val operation_id: String)
data class TeacherRemittanceEdit(val description: String, val amount: Long?, val expected_amount: Long?)
data class TeacherRemittanceRow(val id: Int, val student_name: String, val amount: Long, val description: String?,
    val amount_editable: Boolean = false)
data class TeacherDebtorRow(val student_name: String, val class_name: String?, val amount: Long)

interface TeacherPanelApi {
    @GET("teachers/{id}/classes")
    suspend fun getMyClasses(
        @Path("id") id: Int,
        @Query("student_last_name") surname: String? = null,
        @Query("card_summary") cardSummary: Boolean? = null,
    ): List<TeacherClassItem>

    @POST("teachers/student-directory/search")
    suspend fun studentDirectory(@Body query: TeacherDirectorySearch): List<TeacherDirectoryStudent>

    @GET("teachers/me/class-debtors")
    suspend fun classDebtors(@Query("side") side: String): List<TeacherDebtorRow>

    @POST("teachers/me/remittances")
    suspend fun registerRemittance(@Body input: TeacherRemittanceInput): SimpleResponse

    @GET("teachers/me/remittances")
    suspend fun classRemittances(@Query("course_id") id: Int): List<TeacherRemittanceRow>

    @PATCH("teachers/me/remittances/{id}")
    suspend fun updateRemittance(@Path("id") id: Int, @Body edit: TeacherRemittanceEdit): SimpleResponse

    @GET("teachers/{id}/incomplete_classes")
    suspend fun getTeacherIncompleteClasses(@Path("id") id: Int): List<TeacherClassItem>

    @GET("teachers/{teacher_id}/pending_classes")
    suspend fun getPendingClasses(@Path("teacher_id") teacherId: Int): List<TeacherPendingClassItem>
}


private const val STATE_TEACHER_TODAY_EXPANDED = "teacherTodayExpanded"
private const val STATE_TEACHER_EVENTS_EXPANDED = "teacherEventsExpanded"

class TeacherDashboardActivity : BaseActivity() {

    private var teacherId: Int = -1
    private lateinit var api: TeacherPanelApi
    private lateinit var rv: RecyclerView
    private lateinit var classSurname: TextInputEditText
    private lateinit var classListStatus: TextView
    private var classListRequest: Job? = null
    private var instituteNameRequest: Job? = null
    private val headerHandler = Handler(Looper.getMainLooper())
    private val headerTick = object : Runnable {
        override fun run() {
            val header = TeacherHeaderTime.read()
            findViewById<TextView>(R.id.tvTeacherHeaderShamsiDate).text = header.dateLabel(this@TeacherDashboardActivity)
            findViewById<TextView>(R.id.tvTeacherHeaderClock).text = header.clock
            headerHandler.postDelayed(this, header.nextMinuteMillis)
        }
    }
    private var todaySummaryLoading = false
    private var todayExpanded = false
    private var eventsExpanded = false
    private var eventsRequest: Job? = null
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
        findViewById<View>(R.id.btnTeacherWeeklySchedule).setOnClickListener {
            startActivity(Intent(this, TeacherWeeklyScheduleActivity::class.java))
        }
        findViewById<View>(R.id.btnTeacherTodayToggle).setOnClickListener { setTodayExpanded(!todayExpanded) }
        findViewById<View>(R.id.btnTeacherInstituteContact).setOnClickListener { showInstituteContact() }

        teacherId = intent.getIntExtra("TEACHER_ID", -1)
        setEventsExpanded(savedInstanceState?.getBoolean(STATE_TEACHER_EVENTS_EXPANDED) == true)
        findViewById<View>(R.id.btnTeacherEventsToggle).setOnClickListener {
            setEventsExpanded(!eventsExpanded)
            if (eventsExpanded) fetchTeacherEvents() else eventsRequest?.cancel()
        }
        findViewById<View>(R.id.btnRetryTeacherEvents).setOnClickListener { fetchTeacherEvents(forceRefresh = true) }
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
            fetchInstituteHeaderName()
            if (eventsExpanded) fetchTeacherEvents(forceRefresh = true)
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

        findViewById<MaterialCardView>(R.id.cardAttendance).setOnClickListener {
            showAttendanceActions()
        }

        // The teacher flow uses its own class-scoped, teacher-share-only endpoint.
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
        val teacherMode = userRole == "teacher" || subRole == "teacher"
        findViewById<MaterialCardView>(R.id.cardTeacherTodayAttendance).apply {
            isVisible = teacherMode
            setOnClickListener {
                startActivity(Intent(this@TeacherDashboardActivity, TodayAttendanceActivity::class.java)
                    .putExtra(TodayAttendanceActivity.EXTRA_OWN_CLASSES, true))
            }
        }
        findViewById<MaterialCardView>(R.id.cardFastInvoice).apply {
            isVisible = teacherMode || isAdminUser
            setOnClickListener {
                when {
                    teacherMode -> showClassLookup(onlyActive = true, select = ::showRemittanceStudents)
                    isAdminUser -> startActivity(Intent(this@TeacherDashboardActivity, InvoiceActivity::class.java))
                }
            }
        }

        findViewById<View>(R.id.teacherShortcutRemittances).isVisible = teacherMode || isAdminUser
        findViewById<MaterialCardView>(R.id.cardTeacherRemittances).apply {
            isVisible = teacherMode
            setOnClickListener {
                showClassLookup(
                    title = R.string.tdash_remittance_edit,
                    secondaryAction = LookupAction(R.string.tdash_remittance_delete, ::openRemittanceRemoval),
                    select = ::showRemittanceEdits,
                )
            }
        }

        findViewById<View>(R.id.cardTeacherStudentDirectory).apply {
            isVisible = teacherMode
            setOnClickListener { showStudentDirectory() }
        }
        findViewById<View>(R.id.cardTeacherClasses).setOnClickListener {
            startActivity(TeacherClassesActivity.open(this, teacherId))
        }
        findViewById<View>(R.id.teacherShortcutDebtors).isVisible = teacherMode
        findViewById<View>(R.id.cardTeacherShareDebtors).apply {
            isVisible = teacherMode
            setOnClickListener { showClassDebtors("teacher", R.string.tdash_debt_teacher) }
        }
        findViewById<View>(R.id.cardInstituteShareDebtors).apply {
            isVisible = teacherMode
            setOnClickListener { showClassDebtors("institute", R.string.tdash_debt_institute) }
        }
        findViewById<MaterialCardView>(R.id.cardPendingApproval).setOnClickListener {
            fetchPendingClasses(openAfterLoad = true)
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

        classSurname = findViewById(R.id.teacherClassSurname)
        classListStatus = findViewById(R.id.teacherClassListStatus)
        classSurname.doAfterTextChanged { fetchClasses(debounce = true) }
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

    private fun fetchPendingClasses(openAfterLoad: Boolean = false) {
        if (teacherId == -1) return
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val pending_classes = api.getPendingClasses(teacherId)
                withContext(Dispatchers.Main) {
                    pendingApprovalItems = pending_classes
                    val card = findViewById<MaterialCardView>(R.id.cardPendingApproval)
                    findViewById<TextView>(R.id.pendingApprovalBadge).showCountBadge(pending_classes.size.toLong(),
                        card, R.string.approval_badge_description)
                    if (openAfterLoad) {
                        if (pending_classes.isEmpty()) {
                            Toast.makeText(this@TeacherDashboardActivity, R.string.tdash_pending_empty, Toast.LENGTH_SHORT).show()
                        } else showPendingApprovalDialog()
                    }
                }
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (openAfterLoad) withContext(Dispatchers.Main) {
                    Toast.makeText(this@TeacherDashboardActivity, R.string.common_list_error, Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        headerTick.run()
        fetchInstituteHeaderName()
    }

    override fun onStop() {
        headerHandler.removeCallbacks(headerTick)
        instituteNameRequest?.cancel()
        instituteNameRequest = null
        super.onStop()
    }

    private fun fetchInstituteHeaderName() {
        if (instituteNameRequest?.isActive == true) return
        instituteNameRequest = lifecycleScope.launch {
            try {
                val settings = RetrofitClient.getInstance(this@TeacherDashboardActivity)
                    .create(InstituteSettingsApi::class.java).getSettings()
                ensureActive()
                findViewById<TextView>(R.id.tvTeacherHeaderInstitute).text =
                    settings.name.orEmpty().trim().ifEmpty { getString(R.string.ds_main_header_default) }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                // Keep the last known title (or the same default title as the admin dashboard).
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
        if (eventsExpanded) fetchTeacherEvents()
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
        outState.putBoolean(STATE_TEACHER_EVENTS_EXPANDED, eventsExpanded)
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

    private fun setEventsExpanded(expanded: Boolean) {
        eventsExpanded = expanded
        findViewById<View>(R.id.teacherEventsDetails).isVisible = expanded
        val toggle = findViewById<MaterialButton>(R.id.btnTeacherEventsToggle)
        toggle.setIconResource(if (expanded) R.drawable.ic_today_collapse_24 else R.drawable.ic_today_expand_24)
        ViewCompat.setStateDescription(toggle, getString(
            if (expanded) R.string.ds_main_today_hide else R.string.ds_main_today_show
        ))
    }

    private fun fetchTeacherEvents(forceRefresh: Boolean = false) {
        if (!eventsExpanded || teacherId <= 0) return
        eventsRequest?.cancel()
        val status = findViewById<TextView>(R.id.tvTeacherEventsStatus)
        val retry = findViewById<View>(R.id.btnRetryTeacherEvents)
        val metrics = findViewById<View>(R.id.teacherEventsMetrics)
        status.setText(R.string.message_loading)
        status.isVisible = true
        retry.isVisible = false
        metrics.isVisible = false
        eventsRequest = lifecycleScope.launch {
            try {
                val summary = withContext(Dispatchers.IO) {
                    val api = RetrofitClient.getInstance(this@TeacherDashboardActivity).create(TodaySummaryApi::class.java)
                    TodaySummaryShortCache.getOrFetch(this@TeacherDashboardActivity,
                        "today_summary_teacher_events_$teacherId", TeacherTodaySummary::class.java, forceRefresh) {
                        api.getTeacherTodaySummary(teacherId, includeEvents = true)
                    }.eventsSummary
                }
                if (summary == null) {
                    status.setText(R.string.tdash_events_unavailable)
                } else {
                    renderTeacherEvents(summary)
                    status.isVisible = false
                    metrics.isVisible = true
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                status.setText(R.string.tdash_events_error)
                retry.isVisible = true
            }
        }
    }

    private fun renderTeacherEvents(summary: TeacherEventsSummary) {
        val numbers = java.text.NumberFormat.getIntegerInstance(java.util.Locale.forLanguageTag("fa-IR"))
        fun bind(view: Int, label: Int, value: Long) {
            findViewById<TextView>(view).text = getString(label, numbers.format(value))
        }
        bind(R.id.tvTeacherEventsActive, R.string.tdash_events_active, summary.activeClasses.toLong())
        bind(R.id.tvTeacherEventsCompleted, R.string.tdash_events_completed, summary.completedClasses.toLong())
        bind(R.id.tvTeacherEventsToday, R.string.tdash_events_today, summary.sessionsToday.toLong())
        bind(R.id.tvTeacherEventsWeek, R.string.tdash_events_week, summary.sessionsWeek.toLong())
        bind(R.id.tvTeacherEventsMonth, R.string.tdash_events_month, summary.sessionsMonth.toLong())
        bind(R.id.tvTeacherEventsTeacherUnsettled, R.string.tdash_events_teacher_unsettled, summary.teacherUnsettledMonth)
        bind(R.id.tvTeacherEventsInstituteUnsettled, R.string.tdash_events_institute_unsettled, summary.instituteUnsettledMonth)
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

    private fun showAttendanceActions() {
        val builder = redesignAlertDialog(this)
        val content = LayoutInflater.from(builder.context).inflate(R.layout.dialog_teacher_attendance_actions, null)
        ViewCompat.setAccessibilityPaneTitle(content, getString(R.string.tdash_att_title))
        ViewCompat.setAccessibilityHeading(content.findViewById(R.id.tvTeacherAttendanceActionsTitle), true)
        val dialog = builder.setView(content).create()
        content.findViewById<View>(R.id.btnTeacherAttendanceNew).setOnClickListener {
            dialog.dismiss()
            startActivity(Intent(this, AttendanceClassPickerActivity::class.java))
        }
        content.findViewById<View>(R.id.btnTeacherAttendanceEdit).setOnClickListener {
            dialog.dismiss()
            openPastSessions()
        }
        dialog.show()
    }

    private fun openPastSessions() = startActivity(Intent(this, PastSessionsActivity::class.java))

    private fun fetchClasses(debounce: Boolean = false) {
        if (teacherId <= 0) return
        val surname = classSurname.text?.toString()?.trim()?.takeIf { it.isNotEmpty() }
        classListRequest?.cancel()
        if (debounce) rv.adapter = null
        classListStatus.setText(R.string.message_loading)
        classListStatus.isVisible = true
        classListRequest = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                val list = api.getMyClasses(teacherId, surname)
                ensureActive()
                rv.adapter = TeacherClassAdapter(list, isAdminUser = isAdminUser, onClick = ::showClassActions)
                classListStatus.isVisible = list.isEmpty()
                if (list.isEmpty()) classListStatus.setText(
                    if (surname == null) R.string.tdash_class_list_empty else R.string.tdash_class_search_empty
                )
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                classListStatus.setText(R.string.tdash_class_list_error)
            }
        }
    }

    private data class LookupRow(val label: String, val click: (() -> Unit)? = null)
    private data class LookupAction(val label: Int, val click: () -> Unit)

    private fun openRemittanceRemoval() = startActivity(Intent(this, TransactionManageActivity::class.java))

    private fun showLookup(
        title: Int, hint: Int?, prompt: Int? = null, secondaryAction: LookupAction? = null,
        load: suspend (String) -> List<LookupRow>,
    ) {
        val view = layoutInflater.inflate(R.layout.dialog_teacher_lookup, null)
        val field = view.findViewById<com.google.android.material.textfield.TextInputLayout>(R.id.teacherLookupField)
        val search = view.findViewById<com.google.android.material.textfield.TextInputEditText>(R.id.teacherLookupSearch)
        val rows = view.findViewById<LinearLayout>(R.id.teacherLookupRows)
        val status = view.findViewById<TextView>(R.id.teacherLookupStatus)
        field.isVisible = hint != null
        if (hint != null) field.hint = getString(hint)
        val builder = redesignAlertDialog(this).setTitle(title).setView(view)
            .setPositiveButton(R.string.btn_dismiss, null)
        secondaryAction?.let { action -> builder.setNeutralButton(action.label) { _, _ -> action.click() } }
        val dialog = builder.show()
        dialog.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
        var job: Job? = null
        fun refresh(query: String, debounce: Boolean) {
            job?.cancel()
            rows.removeAllViews()
            status.isVisible = true
            if (prompt != null && query.length < 2) {
                status.setText(prompt)
                return
            }
            status.setText(R.string.message_loading)
            job = lifecycleScope.launch {
                try {
                    if (debounce) delay(300)
                    val results = load(query)
                    ensureActive()
                    if (!dialog.isShowing) return@launch
                    status.isVisible = results.isEmpty()
                    status.setText(R.string.tdash_lookup_empty)
                    for (item in results) {
                        val row = layoutInflater.inflate(R.layout.item_teacher_lookup, rows, false) as TextView
                        row.text = item.label
                        item.click?.let { action ->
                            row.isFocusable = true
                            row.setOnClickListener { dialog.dismiss(); action() }
                        }
                        rows.addView(row)
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    if (dialog.isShowing) status.setText(R.string.common_list_error)
                }
            }
        }
        search.doAfterTextChanged { refresh(it.toString().trim(), debounce = true) }
        dialog.setOnDismissListener { job?.cancel() }
        refresh("", debounce = false)
    }

    private fun showStudentDirectory() = showLookup(
        R.string.tdash_student_directory, R.string.tdash_directory_hint, R.string.tdash_directory_prompt,
    ) { query ->
        val missing = getString(R.string.tdash_contact_not_set)
        api.studentDirectory(TeacherDirectorySearch(query.take(100))).map { student ->
            val phone = student.phone?.takeIf { it.isNotBlank() }?.let {
                BidiFormatter.getInstance(true).unicodeWrap(it, TextDirectionHeuristicsCompat.LTR)
            } ?: missing
            LookupRow(listOf(student.full_name,
                getString(R.string.tdash_contact_line, getString(R.string.tdash_guardian), student.guardian_name?.takeIf { it.isNotBlank() } ?: missing),
                getString(R.string.tdash_contact_line, getString(R.string.tdash_contact_phone), phone)).joinToString("\n"))
        }
    }

    private fun showClassLookup(
        onlyActive: Boolean = false,
        title: Int = R.string.tdash_view_classes,
        secondaryAction: LookupAction? = null,
        select: (TeacherClassItem) -> Unit,
    ) = showLookup(title, R.string.tdash_class_search_hint, secondaryAction = secondaryAction) { query ->
        api.getMyClasses(teacherId, query.take(100).takeIf { it.isNotBlank() }, cardSummary = true)
            .filter { !onlyActive || (it.is_admin_approved && !it.is_suspended) }.map { item ->
            LookupRow(listOfNotNull(item.title, item.code?.takeIf { it.isNotBlank() },
                getString(R.string.cdetail_susp).takeIf { item.is_suspended }).joinToString(" · ")) { select(item) }
        }
    }

    private fun showClassDebtors(side: String, title: Int) = showLookup(title, hint = null) {
        api.classDebtors(side).map { row -> LookupRow(getString(R.string.tdash_debtor_row, row.student_name,
            row.class_name ?: getString(R.string.common_unknown_class), String.format("%,d", row.amount))) }
    }

    private fun showClassActions(item: TeacherClassItem) {
        fun open(destination: Class<*>) = startActivity(Intent(this, destination).apply {
            putExtra("CLASS_ID", item.id)
            putExtra("CLASS_NAME", item.title)
            putExtra("IS_SUSPENDED", item.is_suspended)
        })
        if (item.is_suspended) {
            Toast.makeText(this, R.string.common_class_activate, Toast.LENGTH_LONG).show()
            return
        }
        if (!item.is_admin_approved) {
            open(ClassSetupActivity::class.java)
            return
        }
        val actions = mutableListOf<Pair<Int, () -> Unit>>(
            R.string.tdash_class_details to { open(ClassDetailActivity::class.java) },
            R.string.tdash_class_roster to { startActivity(Intent(this, ClassSetupActivity::class.java).apply {
                putExtra("CLASS_ID", item.id)
                putExtra("CLASS_NAME", item.title)
                putExtra("ROSTER_ONLY", true)
            }) },
            R.string.tdash_opt_new to { startActivity(Intent(this, AttendanceActivity::class.java).apply {
                putExtra("TARGET_COURSE_ID", item.id)
                putExtra("TARGET_COURSE_NAME", item.title)
            }) },
            R.string.tdash_opt_edit to { startActivity(PastSessionsActivity.forClass(this, item.id, item.title, item.code)) },
        )
        if (isAdminUser) actions.add(R.string.tdash_remittance_register to {
            startActivity(InvoiceActivity.forClass(this, item.id, item.title, item.code))
        }) else {
            actions.add(R.string.tdash_remittance_register to { showRemittanceStudents(item) })
            actions.add(R.string.tdash_remittance_edit to { showRemittanceEdits(item) })
        }
        val builder = redesignAlertDialog(this)
        val inflater = LayoutInflater.from(builder.context)
        val content = inflater.inflate(R.layout.dialog_teacher_class_actions, null)
        val title = content.findViewById<TextView>(R.id.teacherClassActionTitle)
        title.text = item.title?.trim()?.takeIf { it.isNotEmpty() } ?: getString(R.string.common_unknown_class)
        ViewCompat.setAccessibilityHeading(title, true)
        ViewCompat.setAccessibilityPaneTitle(content, title.text)
        val list = content.findViewById<LinearLayout>(R.id.teacherClassActionList)
        val dialog = builder.setView(content).setNegativeButton(R.string.btn_dismiss, null).create()
        actions.forEach { (label, runAction) ->
            val button = inflater.inflate(R.layout.item_teacher_class_action, list, false) as MaterialButton
            button.setText(label)
            button.setOnClickListener {
                dialog.dismiss()
                runAction()
            }
            list.addView(button)
        }
        dialog.show()
    }

    private fun showRemittanceStudents(item: TeacherClassItem) = showLookup(R.string.tdash_remittance_register, hint = null) {
        val students = RetrofitClient.getInstance(this).create(ClassListApi::class.java)
            .getClassDetails(item.id).students
        students.filterNot { it.profile_suspended }.map { student ->
            LookupRow(student.student_name) { editRemittance(item, student.enrollment_id, student.student_name) }
        }
    }

    private fun showRemittanceEdits(item: TeacherClassItem) = showLookup(R.string.tdash_remittance_edit, hint = null) {
        api.classRemittances(item.id).map { receipt ->
            LookupRow(getString(R.string.tdash_debtor_row, receipt.student_name, item.title.orEmpty(),
                String.format("%,d", receipt.amount))) { editRemittance(item, null, receipt.student_name, receipt) }
        }
    }

    private fun editRemittance(item: TeacherClassItem, enrollment: Int?, student: String, receipt: TeacherRemittanceRow? = null) {
        val view = layoutInflater.inflate(R.layout.dialog_teacher_remittance, null)
        val identity = view.findViewById<TextView>(R.id.teacherReceiptIdentity)
        val amount = view.findViewById<android.widget.EditText>(R.id.teacherReceiptAmount)
        val cash = view.findViewById<android.widget.CheckBox>(R.id.teacherReceiptCash)
        val note = view.findViewById<android.widget.EditText>(R.id.teacherReceiptNote)
        val status = view.findViewById<TextView>(R.id.teacherReceiptStatus)
        identity.text = getString(R.string.tdash_receipt_identity, student, item.title.orEmpty())
        val editAmount = receipt?.amount_editable == true
        view.findViewById<View>(R.id.teacherReceiptAmountField).isVisible = receipt == null || editAmount
        if (editAmount) amount.setText(receipt?.amount.toString())
        cash.isVisible = receipt == null
        note.setText(receipt?.description.orEmpty())
        val dialog = redesignAlertDialog(this)
            .setTitle(if (receipt == null) R.string.tdash_remittance_register else R.string.tdash_remittance_edit)
            .setView(view).setPositiveButton(R.string.cdetail_edit_save, null)
            .setNegativeButton(R.string.common_cancel, null).show()
        dialog.window?.decorView?.layoutDirection = View.LAYOUT_DIRECTION_RTL
        val save = dialog.getButton(androidx.appcompat.app.AlertDialog.BUTTON_POSITIVE)
        val cancel = dialog.getButton(androidx.appcompat.app.AlertDialog.BUTTON_NEGATIVE)
        var payment: TeacherRemittanceInput? = null
        save.setOnClickListener {
            val text = note.text.toString().trim()
            if (receipt == null && payment == null) {
                val value = InputValidation.normalizeDigits(amount.text.toString().trim()).toLongOrNull()
                if (value == null || value !in 1L..1_000_000_000L || enrollment == null) {
                    amount.error = getString(R.string.tdash_receipt_amount_error)
                    return@setOnClickListener
                }
                payment = TeacherRemittanceInput(enrollment, value, if (cash.isChecked) "cash" else "card", text,
                    java.util.UUID.randomUUID().toString())
            }
            val editedAmount = if (editAmount) InputValidation.normalizeDigits(amount.text.toString()).toLongOrNull() else null
            if (editAmount && (editedAmount == null || editedAmount !in 1L..1_000_000_000L)) {
                amount.error = getString(R.string.tdash_receipt_amount_error)
                return@setOnClickListener
            }
            save.isEnabled = false
            cancel.isEnabled = false
            dialog.setCancelable(false)
            amount.isEnabled = false
            note.isEnabled = false
            cash.isEnabled = false
            status.setText(R.string.message_loading)
            lifecycleScope.launch {
                try {
                    val response = if (receipt != null) api.updateRemittance(receipt.id, TeacherRemittanceEdit(text, editedAmount, receipt.amount))
                        else api.registerRemittance(checkNotNull(payment))
                    dialog.dismiss()
                    Toast.makeText(this@TeacherDashboardActivity, response.message, Toast.LENGTH_SHORT).show()
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    val detail = if (error is retrofit2.HttpException) runCatching {
                        org.json.JSONObject(error.response()?.errorBody()?.string().orEmpty()).opt("detail") as? String
                    }.getOrNull() else null
                    status.text = detail ?: getString(R.string.tdash_receipt_error)
                    save.isEnabled = true
                    cancel.isEnabled = true
                    dialog.setCancelable(true)
                    // An unconfirmed payment stays locked to the same payload and operation ID on retry.
                    note.isEnabled = receipt != null
                    amount.isEnabled = editAmount
                }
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
        val card = android.view.LayoutInflater.from(parent.context)
            .inflate(R.layout.item_class_row, parent, false) as MaterialCardView
        card.setStrokeColor(ColorStateList.valueOf(UiColors.resolve(card.context, R.color.ds_accent)))
        card.strokeWidth = card.resources.getDimensionPixelSize(R.dimen.stroke_emphasis)
        return VH(card)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        val classTitle = item.title?.trim().orEmpty()
        val classCode = item.code?.trim().orEmpty()
        holder.title.text = classTitle.ifEmpty { classCode }
        holder.title.visibility = android.view.View.VISIBLE
        holder.code.text = holder.itemView.context.getString(R.string.tdash_code_row, classCode)
        holder.code.visibility = android.view.View.VISIBLE

        val card = holder.itemView as MaterialCardView
        card.setCardBackgroundColor(teacherClassSurface(card.context, item.bg_color,
            holder.title.currentTextColor, holder.code.currentTextColor))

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

// White is the default class-color sentinel, not a literal night-mode surface.
private fun teacherClassSurface(context: Context, savedColor: String?, title: Int, caption: Int): Int {
    val surface = UiColors.resolve(context, R.color.ds_bg_surface)
    val chosen = savedColor?.trim()?.takeIf { it.isNotEmpty() }?.let {
        try { Color.parseColor(it) } catch (_: IllegalArgumentException) { null }
    } ?: return surface
    if (chosen == Color.WHITE || Color.alpha(chosen) != 255) return surface
    val night = context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
    val preferred = if (night) ColorUtils.blendARGB(surface, chosen, 0.16f) else chosen
    return if (ColorUtils.calculateContrast(title, preferred) >= 4.5 &&
        ColorUtils.calculateContrast(caption, preferred) >= 4.5) preferred else surface
}
