package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.TextView
import android.widget.Toast
import android.widget.ImageView
import androidx.appcompat.app.AlertDialog
import androidx.core.text.htmlEncode
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.HttpException
import retrofit2.http.Body
import retrofit2.http.POST
import retrofit2.http.GET
import retrofit2.http.PUT
import java.io.IOException
import kotlin.math.abs


data class SessionDetailsResponse(
    val session_id: Int,
    val session_code: Int,
    val course_id: Int,
    val class_title: String,
    val class_code: String,
    val teacher_name: String,
    val date: String,
    val attendee_count: Int,
    val items: List<SessionItemDetails>,
    val teacher_session_total: Long? = null,
    val teacher_rate_mode: String? = null
)

data class SessionItemDetails(
    val student_id: Int,
    val name: String,
    val status: String,
    val excused: Boolean,
    val student_code: Int?,
    val fixed_teacher_selected: Boolean? = null
)

internal fun isAlreadySubmittedConflict(code: Int, op: PendingAttendanceStore.Op): Boolean =
    code == 409 && op == PendingAttendanceStore.Op.SUBMIT

class AttendanceActivity : BaseActivity() {

    private val receiptPdf = ReceiptPdfAction(this)

    private var classId: Int = -1
    private var mode: String = "NEW_SESSION" // "NEW_SESSION" or "EDIT_SESSION"
    private var targetSessionCode: Int = -1
    private var editSessionDate: String? = null // FIX (audit-v2/#13): تاریخ اصلی جلسه در حالت ویرایش (نه امروز)

    private val teacherAttendance by lazy {
        val creds = getSharedPreferences("UserCreds", MODE_PRIVATE)
        creds.getString("USER_ROLE", null) == "teacher" || creds.getString("USER_SUB_ROLE", null) == "teacher"
    }
    private val sessionStatusApi by lazy {
        RetrofitClient.getInstance(this).create(TeacherAttendanceSessionStatusApi::class.java)
    }
    private val sessionStatusCard by lazy {
        TeacherAttendanceSessionCard(findViewById(R.id.cardAttendanceSessionStatus))
    }
    private var sessionStatusJob: Job? = null
    private var sessionStatus: AttendanceSessionStatus? = null
    private val requiresNewSessionStatus get() = teacherAttendance && mode != "EDIT_SESSION"

    private lateinit var apiDetails: InvoiceApi // ✅ استفاده از اینترفیس عمومی
    private lateinit var apiSubmit: AttendanceSubmitApi
    private lateinit var rv: RecyclerView

    private val attendanceMap = HashMap<Int, String>() // ID -> Status
    private val excusedMap = HashMap<Int, Boolean>() // ID -> Excused Status (موجه / غیرموجه)
    private var studentList: List<StudentItem> = listOf()
    private var isFixedTeacherShare = false
    private var submittingAttendance = false
    private var selectedAbsences: Set<Int> = emptySet()
    private lateinit var tvNetworkStatus: TextView

    // FIX C10-B2: guard against overlapping queue flushes (onResume can fire while one runs).
    @Volatile private var isFlushingQueue = false
    // FIX C10-B3: live connectivity callback (registered in onStart, released in onStop — never leaks).
    private var networkCallback: ConnectivityManager.NetworkCallback? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_attendance)

        classId = intent.getIntExtra("TARGET_COURSE_ID", -1)
        val className = intent.getStringExtra("TARGET_COURSE_NAME") ?: ""
        mode = intent.getStringExtra("MODE") ?: "NEW_SESSION"
        targetSessionCode = intent.getIntExtra("TARGET_SESSION_CODE", -1)
        if (mode != "EDIT_SESSION" && classId <= 0) {
            openClassPicker()
            return
        }

        tvNetworkStatus = findViewById(R.id.tvNetworkStatus)
        // نمایش صادقانه‌ی وضعیت اتصال واقعی (بدون شبیه‌سازی دستی)
        refreshNetworkStatus()

        if (mode == "EDIT_SESSION") {
            findViewById<TextView>(R.id.tvPageTitle).text = getString(R.string.attendance_edit_title_code, targetSessionCode)
        } else {
            findViewById<TextView>(R.id.tvPageTitle).text = getString(R.string.attendance_title_class, className)
            findViewById<TextView>(R.id.etSessionDate).text = JalaliUtils.todayJalaliString(java.util.TimeZone.getTimeZone("Asia/Tehran")) // FIX (audit-v2/#13): نمایش تاریخ شمسی امروز (قبلاً خالی بود)
        }

        rv = findViewById(R.id.rvAttendanceList)
        rv.layoutManager = LinearLayoutManager(this)

        val retrofit = RetrofitClient.getInstance(this)
        apiDetails = retrofit.create(InvoiceApi::class.java)
        apiSubmit = retrofit.create(AttendanceSubmitApi::class.java)

        if (mode == "EDIT_SESSION") {
            loadSessionDetailsForEdit()
        } else {
            fetchStudents()
        }

        findViewById<MaterialButton>(R.id.btnFinishSession).apply {
            if (mode == "EDIT_SESSION") setText(R.string.missed_save_attendance)
            isEnabled = false
            setOnClickListener { promptConfirmSession() }
        }

        // FIX C10-B3-step5: restore rotation-saved entries (loaders use putIfAbsent, so any order is safe).
        savedInstanceState?.let { state ->
            @Suppress("UNCHECKED_CAST", "DEPRECATION")
            val savedAtt = state.getSerializable("attendance_map") as? HashMap<Int, String>
            @Suppress("UNCHECKED_CAST", "DEPRECATION")
            val savedExc = state.getSerializable("excused_map") as? HashMap<Int, Boolean>
            savedAtt?.let { attendanceMap.putAll(it) }
            savedExc?.let { excusedMap.putAll(it) }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        // FIX C10-B3-step5: rotation/process-death no longer wipes the filled form.
        outState.putSerializable("attendance_map", HashMap(attendanceMap))
        outState.putSerializable("excused_map", HashMap(excusedMap))
        super.onSaveInstanceState(outState)
    }

    override fun onResume() {
        super.onResume()
        if (isFinishing) return
        // به‌روزرسانی صادقانه‌ی وضعیت اتصال هر بار که به صفحه برمی‌گردیم
        refreshNetworkStatus()
        // FIX C10-B2: quiet flush of the offline queue (see flushPendingQueue: never interrupts current work).
        flushPendingQueue()
        // FIX C10-B3: re-render the queue card on every return (covers externally-changed queue).
        refreshQueueCard()
        refreshSessionStatus()
    }

    override fun onStart() {
        super.onStart()
        if (isFinishing) return
        // FIX C10-B3: live connectivity callback — auto-flush as soon as the network returns.
        // registerDefaultNetworkCallback needs API 24+; minSdk is exactly 24.
        val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: android.net.Network) {
                runOnUiThread {
                    refreshNetworkStatus()
                    flushPendingQueue() // guarded by isFlushingQueue: never overlaps onResume's flush
                    if (sessionStatus == null && sessionStatusJob?.isActive != true) refreshSessionStatus()
                }
            }

            override fun onLost(network: android.net.Network) {
                runOnUiThread {
                    refreshNetworkStatus()
                    if (!isNetworkAvailable()) refreshSessionStatus()
                }
            }
        }
        networkCallback = cb
        cm.registerDefaultNetworkCallback(cb)
    }

    override fun onStop() {
        // FIX C10-B3: always release the callback — never leaks past the visible lifetime.
        networkCallback?.let {
            (getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager)
                .unregisterNetworkCallback(it)
            networkCallback = null
        }
        super.onStop()
    }

    /**
     * FIX C10-B2: quiet auto-flush of the offline queue (+ C10-B3: refreshes the queue card).
     * - Runs only when online; overlaps prevented by [isFlushingQueue].
     * - Never shows dialogs, never touches the on-screen form (attendanceMap/studentList).
     * - At most ONE summary Toast, and only if something was actually sent/resolved/failed.
     * - FAILED items (server errors) are left for manual attention (B3 card) — not auto-retried.
     * - Stale SENDING items (a previous flush died mid-flight) are retried: only one flush runs
     *   at a time, so SENDING always means "interrupted", never "in progress elsewhere".
     */
    /**
     * FIX (کلاس-مالی/تازگی): کش سبک صفحهٔ کلاس برای همین کلاس را باطل می‌کند.
     *
     * چرا لازم است؟ ثبت/ویرایش جلسه، بدهی و درآمد کلاس را عوض می‌کند، ولی کش `class_report_*`
     * و `class_students_full_*` دست‌نخورده می‌ماند. اگر کاربر بعد از ثبت، صفحهٔ کلاس را با شبکهٔ
     * قطع (fallback کش ≤۵ دقیقه) باز کند، صفحهٔ کلاس اعداد *قبل از جلسه* را نشان می‌دهد؛ همان باگ
     * «درآمد وصول شده / بدهی به معلم / بدهی به آموزشگاه = ۰ بعد از برگزاری جلسه». الگوی موجود
     * پروژه: `ClassSetupActivity` و `StudentRegisterActivity` هم بعد از تغییر ثبت‌نام همین دو کلید
     * را پاک می‌کنند؛ اینجا همان کار برای تغییر جلسه انجام می‌شود (منطق مالی هیچ تغییری نمی‌کند).
     */
    private fun invalidateClassCaches(courseId: Int) {
        CacheManager.clear(this, "class_report_$courseId")
        CacheManager.clear(this, "class_students_full_$courseId")
    }

    private fun flushPendingQueue() {
        if (!isNetworkAvailable()) return
        if (isFlushingQueue) return
        isFlushingQueue = true
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                var sent = 0
                var resolvedDup = 0
                var failed = 0
                val pending = PendingAttendanceStore.getAll(this@AttendanceActivity)
                    .filter { it.status != PendingAttendanceStore.Status.FAILED }
                for (item in pending) {
                    when (sendQueueItem(item)) {
                        QueueSendResult.SENT -> sent++
                        QueueSendResult.ALREADY_REGISTERED -> resolvedDup++
                        QueueSendResult.NETWORK_DOWN -> break
                        QueueSendResult.FAILED -> failed++
                    }
                }
                withContext(Dispatchers.Main) {
                    refreshQueueCard()
                    if (sent + resolvedDup > 0 && requiresNewSessionStatus) refreshSessionStatus()
                    if (sent + resolvedDup + failed > 0) {
                        val parts = mutableListOf<String>()
                        if (sent > 0) parts.add(getString(R.string.attendance_queue_sent, sent))
                        if (resolvedDup > 0) parts.add(getString(R.string.attendance_queue_dup, resolvedDup))
                        if (failed > 0) parts.add(getString(R.string.attendance_queue_failed, failed))
                        Toast.makeText(this@AttendanceActivity, getString(R.string.attendance_queue_summary, parts.joinToString("؛ ")), Toast.LENGTH_LONG).show()
                    }
                }
            } finally {
                isFlushingQueue = false
            }
        }
    }

    /** FIX C10-B3: outcome of one queued-item send (the store is already updated inside). */
    private enum class QueueSendResult { SENT, ALREADY_REGISTERED, NETWORK_DOWN, FAILED }

    /**
     * FIX C10-B3: sends ONE queued item (shared by auto-flush and manual retry).
     * Suspend; call from Dispatchers.IO. Updates the store, never touches UI.
     */
    private suspend fun sendQueueItem(item: PendingAttendanceStore.PendingItem): QueueSendResult {
        PendingAttendanceStore.updateStatus(
            this, item.id,
            PendingAttendanceStore.Status.SENDING, incTries = true
        )
        return try {
            val payload = SessionSubmitData(
                item.courseId, item.date,
                item.items.map { SessionItem(it.student_id, it.status, it.excused) },
                item.teacher_absence_ids
            )
            if (item.op == PendingAttendanceStore.Op.EDIT && item.targetSessionCode != null) {
                apiSubmit.editSession(item.targetSessionCode, payload)
            } else {
                apiSubmit.submitSession(payload)
            }
            PendingAttendanceStore.remove(this, item.id)
            // FIX (کلاس-مالی/تازگی): ارسال موفق از صف آفلاین هم مثل ثبت آنلاین، اعداد مالی کلاس را
            // عوض کرده؛ کش صفحهٔ همان کلاس پاک می‌شود تا صفحه snapshot قبل از جلسه را نشان ندهد.
            invalidateClassCaches(item.courseId)
            QueueSendResult.SENT
        } catch (e: Exception) {
            // FIX: Bug 19 - cancellation is not a network/UI error.
            if (e is kotlinx.coroutines.CancellationException) throw e
            when (e) {
                is java.io.IOException -> {
                    // Network dropped mid-send: keep the item queued.
                    PendingAttendanceStore.updateStatus(
                        this, item.id,
                        PendingAttendanceStore.Status.PENDING, getString(R.string.attendance_queue_offline)
                    )
                    QueueSendResult.NETWORK_DOWN
                }
                is retrofit2.HttpException -> {
                    if (isAlreadySubmittedConflict(e.code(), item.op)) {
                        // A new session is already registered (e.g. from another device).
                        PendingAttendanceStore.remove(this, item.id)
                        // FIX (کلاس-مالی/تازگی): جلسه از قبل ثبت شده ⇒ مالی همان کلاس تغییر کرده است.
                        invalidateClassCaches(item.courseId)
                        QueueSendResult.ALREADY_REGISTERED
                    } else {
                        val serverMsg = try {
                            e.response()?.errorBody()?.string()?.let { body ->
                                (org.json.JSONObject(body).opt("detail") as? String)?.takeIf { it.isNotBlank() }
                            }
                        } catch (parseErr: Exception) { null }
                        PendingAttendanceStore.updateStatus(
                            this, item.id,
                            PendingAttendanceStore.Status.FAILED,
                            getString(R.string.attendance_http_error, e.code(), serverMsg ?: getString(R.string.attendance_invalid_response))
                        )
                        QueueSendResult.FAILED
                    }
                }
                else -> {
                    PendingAttendanceStore.updateStatus(
                        this, item.id,
                        PendingAttendanceStore.Status.FAILED,
                        e.message ?: getString(R.string.common_unknown_error)
                    )
                    QueueSendResult.FAILED
                }
            }
        }
    }

    /**
     * FIX C10-B3: manual retry of ONE failed item (FAILED = server error, needs human attention).
     * Never retries the whole queue.
     */
    private fun retryQueueItem(itemId: String) {
        if (!isNetworkAvailable()) {
            Toast.makeText(this, getString(R.string.attendance_offline_retry), Toast.LENGTH_SHORT).show()
            return
        }
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val item = PendingAttendanceStore.getAll(this@AttendanceActivity).find { it.id == itemId }
                    ?: return@launch
                val result = sendQueueItem(item)
                withContext(Dispatchers.Main) {
                    when (result) {
                        QueueSendResult.SENT ->
                            Toast.makeText(this@AttendanceActivity, getString(R.string.attendance_submit_ok), Toast.LENGTH_SHORT).show()
                        QueueSendResult.ALREADY_REGISTERED ->
                            Toast.makeText(this@AttendanceActivity, getString(R.string.attendance_submit_dup), Toast.LENGTH_LONG).show()
                        QueueSendResult.NETWORK_DOWN ->
                            Toast.makeText(this@AttendanceActivity, getString(R.string.attendance_submit_netdown), Toast.LENGTH_SHORT).show()
                        QueueSendResult.FAILED -> {
                            val err = PendingAttendanceStore.getAll(this@AttendanceActivity)
                                .find { it.id == itemId }?.lastError ?: getString(R.string.error_server)
                            Toast.makeText(this@AttendanceActivity, getString(R.string.attendance_send_failed, err), Toast.LENGTH_LONG).show()
                        }
                    }
                    refreshQueueCard()
                    if (requiresNewSessionStatus && result in setOf(QueueSendResult.SENT, QueueSendResult.ALREADY_REGISTERED)) {
                        refreshSessionStatus()
                    }
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e
                // Any surprise here leaves the store untouched; the card still shows the item.
            }
        }
    }

    /**
     * FIX C10-B3: re-renders the offline-queue card. Safe to call from any thread.
     * Hidden (gone) when the queue is empty.
     */
    private fun refreshQueueCard() {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            val items = PendingAttendanceStore.getAll(this@AttendanceActivity)
            withContext(Dispatchers.Main) {
                val card = findViewById<View>(R.id.cardQueueStatus)
                val title = findViewById<TextView>(R.id.tvQueueTitle)
                val list = findViewById<ViewGroup>(R.id.llQueueItems)
                list.removeAllViews()
                if (items.isEmpty()) {
                    card.visibility = View.GONE
                    return@withContext
                }
                card.visibility = View.VISIBLE
                title.text = getString(R.string.attendance_queue_title, items.size)
                for (item in items) {
                    val chip = when (item.status) {
                        PendingAttendanceStore.Status.PENDING -> getString(R.string.attendance_status_pending)
                        PendingAttendanceStore.Status.SENDING -> getString(R.string.attendance_status_sending)
                        PendingAttendanceStore.Status.FAILED -> getString(R.string.attendance_queue_failed_label, item.lastError ?: getString(R.string.error_server))
                    }
                    val row = android.widget.LinearLayout(this@AttendanceActivity).apply {
                        orientation = android.widget.LinearLayout.HORIZONTAL
                        gravity = android.view.Gravity.CENTER_VERTICAL
                    }
                    val label = TextView(this@AttendanceActivity).apply {
                        layoutParams = android.widget.LinearLayout.LayoutParams(
                            0, android.widget.LinearLayout.LayoutParams.WRAP_CONTENT, 1f
                        )
                        textSize = 12f
                        val kind = if (item.op == PendingAttendanceStore.Op.EDIT) getString(R.string.attendance_op_edit) else getString(R.string.attendance_op_submit)
                        val where = item.className?.takeIf { it.isNotBlank() } ?: getString(R.string.attendance_class_fallback, item.courseId)
                        text = getString(R.string.attendance_queue_row, kind, where, item.date, chip)
                    }
                    row.addView(label)
                    if (item.status == PendingAttendanceStore.Status.FAILED) {
                        val retry = MaterialButton(this@AttendanceActivity).apply {
                            text = getString(R.string.btn_retry)
                            textSize = 11f
                            isAllCaps = false
                            minimumWidth = 0
                            setOnClickListener { retryQueueItem(item.id) }
                        }
                        row.addView(retry)
                    }
                    list.addView(row)
                }
            }
        }
    }

    private fun isNetworkAvailable(): Boolean {
        val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val network = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(network) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private fun refreshNetworkStatus() {
        if (isNetworkAvailable()) {
            tvNetworkStatus.text = getString(R.string.attendance_net_online)
            tvNetworkStatus.setBackgroundColor(UiColors.resolve(this@AttendanceActivity, R.color.gaj_green_dark))
        } else {
            tvNetworkStatus.text = getString(R.string.attendance_net_offline)
            tvNetworkStatus.setBackgroundColor(UiColors.resolve(this@AttendanceActivity, R.color.gaj_red_error))
        }
    }

    private fun loadSessionDetailsForEdit() {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            // مرحله‌ی ۱: پیدا کردن خودِ جلسه — اگر جلسه نباشد اصلاً سراغ کلاس نمی‌رویم.
            val details: SessionDetailsResponse = try {
                apiSubmit.getSessionDetails(targetSessionCode)
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                Log.e("AttendanceActivity", "loadSessionDetailsForEdit: session lookup failed (code=$targetSessionCode)", e)
                withContext(Dispatchers.Main) {
                    val msg = if (e is HttpException && e.code() == 404) getString(R.string.attendance_session_not_found) else describeApiError(e)
                    Toast.makeText(this@AttendanceActivity, msg, Toast.LENGTH_LONG).show()
                    if (!isFinishing) finish()
                }
                return@launch
            }

            classId = details.course_id
            editSessionDate = details.date // FIX (audit-v2/#13): حفظ تاریخ اصلی جلسه برای پس‌فرستادن

            // FIX(null-class): کلاس جلسه باید قبل از هر درخواست معتبر باشد.
            if (classId <= 0) {
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@AttendanceActivity, getString(R.string.attendance_class_deleted), Toast.LENGTH_LONG).show()
                    if (!isFinishing) finish()
                }
                return@launch
            }

            // مرحله‌ی ۲: لود و نمایش لیست دانش‌آموزان از روی کلاس متناظر
            try {
                val classResponse = apiDetails.getClassDetails(classId)
                // Edit the original meeting roster, never auto-add a later class enrollee.
                val originalStudentIds = details.items.map { it.student_id }.toSet()
                studentList = classResponse.students.filter { it.student_id in originalStudentIds }
                val attendanceEditable = studentList.isNotEmpty() && studentList.size == originalStudentIds.size
                isFixedTeacherShare = when (details.teacher_rate_mode) {
                    "fixed" -> true
                    "per_student" -> false
                    else -> details.teacher_session_total != null || classResponse.course_info?.teacher_session_total != null
                }
                selectedAbsences = details.items.filter { it.fixed_teacher_selected == true }.map { it.student_id }.toSet()

                // پر کردن وضعیت حضور غیاب‌های قدیمی
                details.items.forEach { item ->
                    attendanceMap.putIfAbsent(item.student_id, item.status)
                    excusedMap.putIfAbsent(item.student_id, item.excused)
                }

                withContext(Dispatchers.Main) {
                    findViewById<TextView>(R.id.tvPageTitle).text = getString(R.string.attendance_edit_loaded, details.session_code, details.class_title)
                    showClassIdentity(details.class_title, details.class_code, details.teacher_name)
                    findViewById<TextView>(R.id.etSessionDate).apply {
                        text = details.date
                        setOnClickListener {
                            val original = editSessionDate?.takeIf { it.isNotBlank() } ?: return@setOnClickListener
                            MissedSessionDialogs(this@AttendanceActivity).changeDate(targetSessionCode, original) { updated ->
                                editSessionDate = updated
                                text = updated
                                invalidateClassCaches(classId)
                                refreshSessionStatus()
                            }
                        }
                    }
                    findViewById<com.google.android.material.textfield.TextInputLayout>(R.id.sessionDateContainer).apply {
                        hint = getString(R.string.missed_date_label)
                        helperText = getString(R.string.missed_change_date)
                    }
                    findViewById<MaterialButton>(R.id.btnFinishSession).isEnabled = attendanceEditable
                    refreshSessionStatus()
                    if (!attendanceEditable) {
                        Toast.makeText(this@AttendanceActivity, R.string.missed_original_roster_inactive, Toast.LENGTH_LONG).show()
                    }
                    rv.adapter = AttendanceAdapter(studentList, attendanceMap, excusedMap)
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                // FIX(null-class): پیام مشخص برای کلاس حذف‌شده + لاگ کامل خطا.
                Log.e("AttendanceActivity", "loadSessionDetailsForEdit: class details failed (classId=$classId)", e)
                withContext(Dispatchers.Main) {
                    val msg = if (e is HttpException && e.code() == 404) getString(R.string.attendance_class_deleted) else describeApiError(e)
                    Toast.makeText(this@AttendanceActivity, msg, Toast.LENGTH_LONG).show()
                    if (!isFinishing) finish()
                }
            }
        }
    }

    private fun fetchStudents() {
        // FIX(null-class): classId=-1/0 هرگز به سرور فرستاده نمی‌شود (جلوگیری از GET /classes/-1/details).
        if (classId <= 0) {
            openClassPicker()
            return
        }
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                // دریافت لیست دانش‌آموزان از API جزئیات کلاس
                val response = apiDetails.getClassDetails(classId)
                studentList = response.students.filterNot { it.is_suspended }
                isFixedTeacherShare = response.course_info?.teacher_session_total != null
                selectedAbsences = emptySet()

                // پیش‌فرض همه حاضر و غیرموجه (putIfAbsent: مقادیر بازیابی‌شده از چرخش گوشی حفظ شود)
                studentList.forEach {
                    attendanceMap.putIfAbsent(it.student_id, "Present")
                    excusedMap.putIfAbsent(it.student_id, false)
                }

                withContext(Dispatchers.Main) {
                    showClassIdentity(response.course_info?.title ?: intent.getStringExtra("TARGET_COURSE_NAME"),
                        response.course_info?.code, response.teacher_name ?: studentList.firstOrNull()?.teacher_name)
                    updateNewSessionButton()
                    if (studentList.isEmpty()) Toast.makeText(this@AttendanceActivity,
                        R.string.screens_attendance_empty_roster, Toast.LENGTH_LONG).show()
                    rv.adapter = AttendanceAdapter(studentList, attendanceMap, excusedMap)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                // FIX(null-class): لاگ کامل (با stack trace) + پیام تفکیک‌شده بر اساس نوع خطا.
                Log.e("AttendanceActivity", "fetchStudents failed (classId=$classId)", e)
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@AttendanceActivity, describeApiError(e), Toast.LENGTH_LONG).show()
                    // خطای قطعی (ناموجود/بدون‌دسترسی/منقضی‌شده): ماندن روی صفحه‌ی خالی معنا ندارد.
                    if (e is HttpException && e.code() in setOf(401, 403, 404) && !isFinishing) finish()
                }
            }
        }
    }

    // FIX(null-class): تفکیک انواع خطا و نمایش پیام قابل فهم (401/403/404/5xx/شبکه).
    private fun describeApiError(e: Throwable): String {
        return when (e) {
            is HttpException -> {
                val detail = e.response()?.errorBody()?.string()?.let { body ->
                    try {
                        val value = org.json.JSONObject(body).optString("detail")
                        value.ifBlank { null }
                    } catch (ignored: Exception) { null }
                }
                when (e.code()) {
                    401 -> getString(R.string.attendance_unauthorized)
                    403 -> getString(R.string.attendance_no_permission)
                    404 -> detail ?: getString(R.string.attendance_not_found)
                    else -> getString(R.string.attendance_server_error, e.code(), detail ?: "")
                }
            }
            is IOException -> getString(R.string.attendance_network_error)
            else -> getString(R.string.attendance_class_list_error)
        }
    }

    private fun showClassIdentity(title: String?, code: String?, teacherName: String?) {
        findViewById<TextView>(R.id.tvAttendanceClassIdentity).apply {
            text = EnrollmentLabels.classIdentity(this@AttendanceActivity, title, code, teacherName)
            visibility = View.VISIBLE
        }
    }

    private fun openClassPicker() {
        startActivity(Intent(this, AttendanceClassPickerActivity::class.java))
        finish()
    }

    private fun updateNewSessionButton() {
        findViewById<MaterialButton>(R.id.btnFinishSession).isEnabled = !submittingAttendance &&
            studentList.isNotEmpty() && (!requiresNewSessionStatus || sessionStatus?.canSubmitNew == true)
    }

    private fun refreshSessionStatus() {
        if (!teacherAttendance || isFinishing || classId <= 0) return
        val editing = mode == "EDIT_SESSION"
        val code = targetSessionCode.takeIf { editing && it > 0 }
        val date = if (editing) editSessionDate else null
        if (editing && (code == null || date == null)) return
        sessionStatusJob?.cancel()
        sessionStatus = null
        if (!editing) updateNewSessionButton()
        fun render(status: AttendanceSessionStatus?, loading: Boolean = false) {
            sessionStatusCard.render(status, loading, retry = ::refreshSessionStatus) { exactCode ->
                startActivity(Intent(this, AttendanceActivity::class.java).apply {
                    putExtra("MODE", "EDIT_SESSION")
                    putExtra("TARGET_SESSION_CODE", exactCode)
                })
            }
        }
        if (!isNetworkAvailable()) {
            render(null)
            return
        }
        render(null, loading = true)
        sessionStatusJob = lifecycleScope.launch {
            val result = try {
                sessionStatusApi.status(classId, date, code)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                null
            }
            sessionStatus = result
            if (!editing) {
                if (result != null) findViewById<TextView>(R.id.etSessionDate).text = result.date
                updateNewSessionButton()
            }
            render(result)
        }
    }

    private fun promptConfirmSession() {
        val titleText = if (mode == "EDIT_SESSION") getString(R.string.attendance_confirm_edit_title) else getString(R.string.attendance_confirm_submit_title)
        val messageText = when {
            mode == "EDIT_SESSION" -> getString(R.string.attendance_confirm_edit_msg)
            requiresNewSessionStatus -> {
                val current = sessionStatus?.takeIf { it.canSubmitNew } ?: return
                getString(R.string.att_status_confirm, TeacherAttendanceSessionCard.persianDigits(current.number.toString()))
            }
            else -> getString(R.string.attendance_confirm_submit_msg)
        }

        val dialog = redesignAlertDialog(this)
            .setTitle(titleText)
            .setMessage(messageText)
            .setPositiveButton(getString(R.string.common_yes)) { _, _ -> submitSession() }
            .setNegativeButton(getString(R.string.common_no), null)
            .create()

        dialog.show()
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setTextColor(UiColors.resolve(this@AttendanceActivity, R.color.status_success))
        dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(UiColors.resolve(this@AttendanceActivity, R.color.status_danger))
    }

    private fun submitSession() {
        if (studentList.isEmpty()) return

        // بسته‌بندی اطلاعات حضور و غیاب مجهز به فیلد موجه/غیرموجه بودن غیبت
        val items = studentList.map { student ->
            val status = attendanceMap[student.student_id] ?: "Present"
            val excused = excusedMap[student.student_id] ?: false
            SessionItem(student.student_id, status, excused)
        }

        // FIX (audit-v2/#13): ثبت → امروزِ شمسی (JalaliUtils)؛ ویرایش → تاریخ اصلی جلسه (قبلاً امروزِ میلادی برای هر دو بود).
        val today = JalaliUtils.todayJalaliString(java.util.TimeZone.getTimeZone("Asia/Tehran"))
        val date = when {
            mode == "EDIT_SESSION" -> editSessionDate ?: today
            requiresNewSessionStatus -> sessionStatus?.takeIf { it.canSubmitNew }?.date ?: return
            else -> today
        }
        val data = SessionSubmitData(classId, date, items)

        // بررسی واقعی اتصال: بدون شبکه اجازه‌ی ثبت نده؛ اطلاعات روی صفحه می‌ماند تا وصل شود.
        refreshNetworkStatus()
        if (!isNetworkAvailable()) {
            Toast.makeText(this, getString(R.string.attendance_offline_kept), Toast.LENGTH_LONG).show()
            return
        }

        val names = studentList.associate { it.student_id to it.student_name }
        val absences = items.filter { it.status == "Absent" }.map {
            TeacherShareAbsence(it.student_id, names.getValue(it.student_id), it.excused)
        }
        if (isFixedTeacherShare && absences.isNotEmpty()) {
            showTeacherShareAbsences(this, absences, selectedAbsences) { selected ->
                selectedAbsences = selected.toSet()
                executeSessionSubmissionOnServer(data.copy(teacher_absence_ids = selected))
            }
        } else {
            executeSessionSubmissionOnServer(data)
        }
    }

    private fun executeSessionSubmissionOnServer(data: SessionSubmitData) {
        if (submittingAttendance) return
        if (requiresNewSessionStatus && sessionStatus?.takeIf { it.canSubmitNew }?.date != data.date) return
        submittingAttendance = true
        val finishButton = findViewById<MaterialButton>(R.id.btnFinishSession)
        finishButton.isEnabled = false
        val submittedNames = studentList.associate { it.student_id to it.student_name }
        val submittedStudentIds = data.items.map { it.student_id }.distinct()
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val res = if (mode == "EDIT_SESSION") {
                    apiSubmit.editSession(targetSessionCode, data)
                } else {
                    apiSubmit.submitSession(data)
                }
                // FIX (کلاس-مالی/تازگی): بعد از ثبت/ویرایش موفق جلسه، snapshot قبل از جلسهٔ صفحهٔ کلاس
                // بی‌اعتبار شود؛ وگرنه بازگشت به صفحهٔ کلاس (یا حالت آفلاین با کش ≤۵ دقیقه) همان
                // «درآمد وصول شده / بدهی به معلم / بدهی به آموزشگاه» قدیمی — مثلاً صفر — را نشان می‌داد.
                invalidateClassCaches(data.course_id)
                withContext(Dispatchers.Main) {
                    if (requiresNewSessionStatus) refreshSessionStatus()
                    showAttendancePrintDialog(res, submittedStudentIds, submittedNames)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                // FIX C10-B1: split network failures from real server errors (was one generic message).
                // NOTE: runs on Dispatchers.IO, so reading errorBody here is safe.
                val userMessage = when (e) {
                    is java.io.IOException -> {
                        // Network cut (UnknownHost/SocketTimeout/Connect) — NOT a server rejection.
                        // FIX C10-B2: persist into the durable queue — survives rotation/process death.
                        val queued = try {
                            PendingAttendanceStore.add(
                                this@AttendanceActivity,
                                PendingAttendanceStore.PendingItem(
                                    op = if (mode == "EDIT_SESSION") PendingAttendanceStore.Op.EDIT else PendingAttendanceStore.Op.SUBMIT,
                                    targetSessionCode = targetSessionCode.takeIf { mode == "EDIT_SESSION" && it != -1 },
                                    courseId = classId,
                                    className = intent.getStringExtra("TARGET_COURSE_NAME"),
                                    date = data.date,
                                    teacher_absence_ids = data.teacher_absence_ids,
                                    items = data.items.map { PendingAttendanceStore.PendingStudent(it.student_id, it.status, it.excused) }
                                )
                            )
                            true
                        } catch (storeErr: Exception) { false }
                        // FIX C10-B3: re-render the card so the new item shows immediately.
                        refreshQueueCard()
                        if (queued) getString(R.string.attendance_queued_ok)
                        else getString(R.string.attendance_queue_save_failed)
                    }
                    is retrofit2.HttpException -> {
                        val serverMsg = try {
                            e.response()?.errorBody()?.string()?.let { body ->
                                (org.json.JSONObject(body).opt("detail") as? String)?.takeIf { it.isNotBlank() }
                            }
                        } catch (parseErr: Exception) { null }
                        when (e.code()) {
                            409 -> getString(R.string.common_err_with_detail, serverMsg ?: getString(R.string.attendance_already_registered))
                            400, 404, 422 -> getString(R.string.common_err_with_detail, serverMsg ?: getString(R.string.attendance_validation_check))
                            in 500..599 -> getString(R.string.attendance_server_error_retry, e.code())
                            else -> getString(R.string.attendance_http_fallback, e.code(), serverMsg ?: getString(R.string.common_retry_later))
                        }
                    }
                    else -> getString(R.string.attendance_submit_failed, e.message ?: getString(R.string.common_unknown_error))
                }
                withContext(Dispatchers.Main) {
                    refreshNetworkStatus()
                    submittingAttendance = false
                    if (requiresNewSessionStatus) refreshSessionStatus() else finishButton.isEnabled = true
                    Toast.makeText(this@AttendanceActivity, userMessage, Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun showAttendancePrintDialog(
        res: SessionResponse,
        submittedStudentIds: List<Int>,
        submittedNames: Map<Int, String>
    ) {
        val retrofit = RetrofitClient.getInstance(this)
        val detailsApi = retrofit.create(ClassDetailApi::class.java)
        val settingsApi = retrofit.create(InstituteSettingsApi::class.java)
        
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val fullReport = detailsApi.getClassReport(classId)
                val studentsFull = detailsApi.getClassStudentsFull(classId)
                val settings = settingsApi.getSettings()

                withContext(Dispatchers.Main) {
                    val codeVal = res.session_code?.toString() ?: "—"
                    val instAddress = settings.address
                    val instPhone = settings.phone
                    val instFooter = settings.footer_text ?: getString(R.string.common_thanks)
                    
                    val teacherName = fullReport.info.teacher_name
                    val classCode = fullReport.info.code
                    
                    val totalDebtTeacher = studentsFull.students.sumOf { it.debt_teacher }
                    val totalDebtInstitute = studentsFull.students.sumOf { it.debt_institute }
                    val totalPaidTeacher = studentsFull.students.sumOf { it.paid_teacher }
                    val totalPaidInstitute = studentsFull.students.sumOf { it.paid_institute }

                    val rosterNames = studentsFull.students.associate { it.student_id to it.student_name }
                    val classStudentCount = getString(R.string.attendance_doc_roster_count, rosterNames.size)
                    val classSessionCount = getString(
                        R.string.attendance_doc_session_count,
                        studentsFull.students.maxOfOrNull { it.present_count } ?: 0,
                    )
                    val sessionStudentHeading = getString(R.string.attendance_doc_session_students)
                    val sessionStudentRows = submittedStudentIds.mapIndexed { index, id ->
                        val name = submittedNames[id]?.takeIf { it.isNotBlank() }
                            ?: rosterNames[id]?.takeIf { it.isNotBlank() }
                            ?: getString(R.string.attendance_doc_unknown_name)
                        getString(R.string.attendance_doc_student_row, index + 1, name)
                    }
                    val sessionRoster = listOf(sessionStudentHeading) + sessionStudentRows
                    val sessionRosterHtml = sessionRoster.joinToString("") { "<div>${it.htmlEncode()}</div>" }
                    
                    val studentRows = studentsFull.students.mapIndexed { index, student ->
                        val paidTeacher = student.paid_teacher
                        val paidInstitute = student.paid_institute
                        val debtTeacher = student.debt_teacher
                        val debtInstitute = student.debt_institute

                        """
                        <tr>
                            <td>${index + 1}. ${student.student_name.htmlEncode()}</td>
                            <td>${String.format("%,d", debtTeacher)} / ${String.format("%,d", debtInstitute)}</td>
                            <td>${String.format("%,d", paidTeacher)} / ${String.format("%,d", paidInstitute)}</td>
                        </tr>
                        """
                    }.joinToString("")

                    val htmlContent = """
                        <html lang="fa" dir="rtl">
                        <head>
                            <meta charset="UTF-8">
                            <style>
                                body { width: 80mm; font-family: Tahoma, sans-serif; direction: rtl; padding: 10px; margin: 0; font-size: 11px; }
                                .header { text-align: center; border-bottom: 1px dashed #333; padding-bottom: 8px; margin-bottom: 15px; }
                                .title { font-size: 13px; font-weight: bold; }
                                .row { margin-bottom: 5px; font-size: 11px; }
                                .label { font-weight: bold; }
                                .footer { margin-top: 15px; text-align: center; font-size: 9px; color: #555; border-top: 1px dashed #333; padding-top: 6px; }
                                table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 9px; }
                                th, td { border: 1px solid #ddd; padding: 4px; text-align: center; }
                                th { background-color: #f5f5f5; }
                                tr { break-inside: avoid; }
                                .session-roster { overflow-wrap: anywhere; margin: 8px 0; }
                                .session-roster > div { break-inside: avoid; }
                                .session-roster > div:first-child { font-weight: bold; break-after: avoid; }
                            </style>
                        </head>
                        <body>
                            <div class="header">
                                <div class="title">${getString(R.string.attendance_html_title)}</div>
                                <div>${settings.name.htmlEncode()}</div>
                                <div style="font-size: 9px; margin-top: 4px;">${getString(R.string.attendance_html_contact, instAddress, instPhone).htmlEncode()}</div>
                                <div style="font-size: 10px; font-weight: bold; margin-top: 6px;">${getString(R.string.attendance_html_doc, codeVal)}</div>
                            </div>

                            <div style="padding: 5px;">
                                <div class="row"><span class="label">${getString(R.string.attendance_lbl_teacher)}</span> ${teacherName.htmlEncode()}</div>
                                <div class="row"><span class="label">${getString(R.string.attendance_lbl_class)}</span> ${classCode.htmlEncode()}</div>
                                <div class="row"><span class="label">${getString(R.string.attendance_lbl_present)}</span> ${res.details?.present_count ?: 0} ${getString(R.string.attendance_present_suffix)}</div>
                                <div class="row"><span class="label">${getString(R.string.attendance_lbl_debt)}</span> ${String.format("%,d", totalDebtTeacher)} / ${String.format("%,d", totalDebtInstitute)} ${getString(R.string.attendance_toman)}</div>
                                <div class="row"><span class="label">${getString(R.string.attendance_lbl_paid)}</span> ${String.format("%,d", totalPaidTeacher)} / ${String.format("%,d", totalPaidInstitute)} ${getString(R.string.attendance_toman)}</div>
                                
                                <div class="row label">${classStudentCount.htmlEncode()}</div>
                                <div class="row label">${classSessionCount.htmlEncode()}</div>
                                <div class="session-roster">$sessionRosterHtml</div>
                                <div class="row label">${getString(R.string.attendance_pdf_list).htmlEncode()}</div>
                                <table>
                                    <thead>
                                        <tr>
                                            <th>${getString(R.string.classes_students)}</th>
                                            <th>${getString(R.string.attendance_th_debt)}</th>
                                            <th>${getString(R.string.attendance_th_paid)}</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        $studentRows
                                    </tbody>
                                </table>
                            </div>

                            <div class="footer">
                                ${instFooter.htmlEncode()}
                            </div>
                        </body>
                        </html>
                    """.trimIndent()

                    val dialogView = LayoutInflater.from(this@AttendanceActivity).inflate(R.layout.dialog_remittance_success, null)
                    
                    val imgSuccessIcon = dialogView.findViewById<ImageView>(R.id.imgSuccessIcon)
                    if (imgSuccessIcon != null) {
                        imgSuccessIcon.alpha = 0f
                        imgSuccessIcon.scaleX = 0f
                        imgSuccessIcon.scaleY = 0f
                        imgSuccessIcon.animate()
                            .alpha(1f)
                            .scaleX(1f)
                            .scaleY(1f)
                            .setDuration(AnimationConstants.ANIM_TRANSITION)
                            .setInterpolator(android.view.animation.OvershootInterpolator())
                            .start()
                    }

                    val dialog = redesignAlertDialog(this@AttendanceActivity)
                        .setView(dialogView)
                        .setCancelable(false)
                        .create()

                    val sessionSummary = getString(R.string.attendance_receipt_ok, codeVal,
                        String.format(java.util.Locale.getDefault(), "%,d", res.details?.teacher_share ?: 0), String.format(java.util.Locale.getDefault(), "%,d", res.details?.institute_share ?: 0))
                    dialogView.findViewById<TextView>(R.id.tvSuccessMessage).text = sessionSummary
                    dialogView.findViewById<TextView>(R.id.tvSuccessMessage).gravity = android.view.Gravity.CENTER

                    // دکمه ثبت مجدد نیازی نیست
                    dialogView.findViewById<com.google.android.material.button.MaterialButton>(R.id.btnRegisterAgain).visibility = View.GONE

                    val btnPrint = dialogView.findViewById<com.google.android.material.button.MaterialButton>(R.id.btnPrintRemittance)
                    btnPrint.text = getString(R.string.attendance_print_receipt)
                    btnPrint.setOnClickListener {
                        btnPrint.isEnabled = false
                        val printView = android.webkit.WebView(this@AttendanceActivity)
                        printView.webViewClient = object : android.webkit.WebViewClient() {
                            override fun onPageFinished(view: android.webkit.WebView, url: String) {
                                view.webViewClient = android.webkit.WebViewClient()
                                btnPrint.isEnabled = true
                                if (!dialog.isShowing || isFinishing || isDestroyed) {
                                    view.destroy()
                                    return
                                }
                                val manager = getSystemService(android.content.Context.PRINT_SERVICE) as android.print.PrintManager
                                val adapter = view.createPrintDocumentAdapter("Attendance_Session_$codeVal")
                                manager.print("Kharazmi_Attendance_Session_$codeVal", adapter, android.print.PrintAttributes.Builder().build())
                            }
                        }
                        printView.loadDataWithBaseURL(null, htmlContent, "text/html", "UTF-8", null)
                    }

                    val details = listOf(
                        getString(R.string.attendance_pdf_teacher, teacherName, classCode),
                        classStudentCount,
                        classSessionCount,
                        getString(R.string.attendance_pdf_debt, String.format(java.util.Locale.getDefault(), "%,d", totalDebtTeacher), String.format(java.util.Locale.getDefault(), "%,d", totalDebtInstitute)),
                        getString(R.string.attendance_pdf_paid, String.format(java.util.Locale.getDefault(), "%,d", totalPaidTeacher), String.format(java.util.Locale.getDefault(), "%,d", totalPaidInstitute)),
                    )
                    dialogView.findViewById<TextView>(R.id.tvReceiptSuccessTitle).setText(R.string.receipt_attendance_success)
                    dialogView.findViewById<TextView>(R.id.tvReceiptDetails).apply {
                        text = (details + listOf("") + sessionRoster).joinToString("\n")
                        visibility = View.VISIBLE
                    }
                    val btnSavePdf = dialogView.findViewById<MaterialButton>(R.id.btnSaveAsPdf)
                    receiptPdf.bind(btnSavePdf, "Attendance_Session_${res.session_code ?: res.session_id}.pdf") {
                        listOf(settings.name, getString(R.string.attendance_pdf_title), sessionSummary) + details +
                            listOf("") + sessionRoster +
                            listOf("", getString(R.string.attendance_pdf_list)) + studentsFull.students.map { s ->
                                getString(R.string.attendance_pdf_row, s.student_name, s.debt_teacher,
                                    s.debt_institute, s.paid_teacher, s.paid_institute)
                            } + listOf("", instFooter)
                    }

                    val btnClose = dialogView.findViewById<com.google.android.material.button.MaterialButton>(R.id.btnClose)
                    btnClose.setOnClickListener {
                        dialog.dismiss()
                        finish()
                    }

                    dialog.show()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                android.util.Log.e("AttendanceActivity", "showAttendancePrintDialog failed", e)
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@AttendanceActivity, getString(R.string.attendance_receipt_error), Toast.LENGTH_SHORT).show()
                    finish()
                }
            }
        }
    }
}

// آداپتور حضور و غیاب ارتقا یافته
class AttendanceAdapter(
    private val list: List<StudentItem>,
    private val map: HashMap<Int, String>,
    private val excusedMap: HashMap<Int, Boolean>
) : RecyclerView.Adapter<AttendanceAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val name: TextView = v.findViewById(R.id.tvStName)
        val rg: RadioGroup = v.findViewById(R.id.rgStatus)
        val rgAbsenceType: RadioGroup = v.findViewById(R.id.rgAbsenceType)
        val rbUnexcused: RadioButton = v.findViewById(R.id.rbUnexcused)
        val rbExcused: RadioButton = v.findViewById(R.id.rbExcused)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_attendance, parent, false)
        return VH(v).also { holder ->
            arrangeAttendanceChoices(holder.rg, holder.rgAbsenceType)
        }
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.name.text = item.student_name

        // کلیک روی نام برای باز کردن پروفایل
        holder.name.setOnClickListener {
            val intent = Intent(holder.itemView.context, StudentProfileActivity::class.java)
            intent.putExtra("STUDENT_ID", item.student_id)
            holder.itemView.context.startActivity(intent)
        }

        holder.rg.setOnCheckedChangeListener(null)
        holder.rgAbsenceType.setOnCheckedChangeListener(null)

        // بازگرداندن وضعیت قبلی رادیوباتن‌ها
        when (map[item.student_id]) {
            "Present" -> {
                holder.rg.check(R.id.rbPresent)
                holder.rgAbsenceType.visibility = View.GONE
            }
            "Absent" -> {
                holder.rg.check(R.id.rbAbsent)
                holder.rgAbsenceType.visibility = View.VISIBLE
                if (excusedMap[item.student_id] == true) {
                    holder.rgAbsenceType.check(R.id.rbExcused)
                } else {
                    holder.rgAbsenceType.check(R.id.rbUnexcused)
                }
            }
            "Late" -> {
                holder.rg.check(R.id.rbLate)
                holder.rgAbsenceType.visibility = View.GONE
            }
        }

        // گوش دادن به تغییر وضعیت حضور غیاب
        holder.rg.setOnCheckedChangeListener { _, checkedId ->
            val status = when (checkedId) {
                R.id.rbPresent -> "Present"
                R.id.rbAbsent -> "Absent"
                else -> "Late"
            }
            map[item.student_id] = status
            
            if (status == "Absent") {
                holder.rgAbsenceType.visibility = View.VISIBLE
                // پیش‌فرض غیرموجه
                excusedMap[item.student_id] = holder.rbExcused.isChecked
            } else {
                holder.rgAbsenceType.visibility = View.GONE
                excusedMap[item.student_id] = false
            }
        }

        // گوش دادن به تغییر وضعیت موجه/غیرموجه بودن غیبت
        holder.rgAbsenceType.setOnCheckedChangeListener { _, checkedId ->
            val isExcused = checkedId == R.id.rbExcused
            excusedMap[item.student_id] = isExcused
        }
    }

    override fun getItemCount() = list.size
}
