package com.example.kharazmiadmin

import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.atomic.AtomicBoolean

// ==========================================
// 🎥 صفحه‌ی «کلاس زنده» معلم
// این صفحه روی همان زیرساخت ثبت جلسه سوار است؛ فقط یک لایه‌ی وضعیت زنده اضافه
// می‌کند و در پایان، مسیر موجود (end_live -> submit_session) را صدا می‌زند.
// ==========================================

class LiveClassActivity : BaseActivity() {

    private var courseId: Int = -1
    private var liveSessionId: Int = -1
    private var startedAtTs: Long = System.currentTimeMillis() / 1000
    private var classTitle: String = ""
    private var maxMinutes: Int? = null

    private lateinit var api: LiveApi
    private lateinit var apiDetails: InvoiceApi
    private lateinit var rv: RecyclerView
    private lateinit var tvLiveIndicator: TextView
    private lateinit var tvStartedAt: TextView
    private lateinit var btnStartLive: MaterialButton
    private lateinit var btnEndLive: MaterialButton
    private lateinit var btnCancelLive: MaterialButton

    private val statusMap = HashMap<Int, String>()   // student_id -> Present/Absent/Late
    private val excusedMap = HashMap<Int, Boolean>() // student_id -> excused
    private var studentList: List<StudentItem> = listOf()

    private val handler = Handler(Looper.getMainLooper())
    private val timerRunnable = object : Runnable {
        override fun run() {
            updateElapsed()
            handler.postDelayed(this, 1000)
        }
    }

    // برای جلوگیری از هم‌زمانی ارسال چند snapshot (جلوگیری از بار اضافه)
    private val syncInFlight = AtomicBoolean(false)
    private val syncPending = AtomicBoolean(false)
    // همه‌ی save/status و پایان/لغو از یک قفل عبور می‌کنند تا snapshot قدیمی
    // بعد از snapshot نهایی یا بعد از لغو روی سرور ننشیند.
    private val liveApiMutex = Mutex()
    private var endingLive = false
    private var pendingAbsences: List<TeacherShareAbsence>? = null
    private var fixedTeacherShare = false
    private val syncHandler = Handler(Looper.getMainLooper())
    private val syncRunnable = object : Runnable {
        override fun run() { pushSnapshot() }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_live_class)

        courseId = intent.getIntExtra("TARGET_COURSE_ID", -1)
        classTitle = intent.getStringExtra("TARGET_COURSE_NAME") ?: ""
        liveSessionId = intent.getIntExtra("LIVE_SESSION_ID", -1)
        startedAtTs = intent.getLongExtra("STARTED_AT_TS", System.currentTimeMillis() / 1000)

        tvLiveIndicator = findViewById(R.id.tvLiveIndicator)
        tvStartedAt = findViewById(R.id.tvLiveStartedAt)
        rv = findViewById(R.id.rvLiveStudents)
        rv.layoutManager = LinearLayoutManager(this)
        btnStartLive = findViewById(R.id.btnStartLive)
        btnEndLive = findViewById(R.id.btnEndLive)
        btnCancelLive = findViewById(R.id.btnCancelLive)

        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(LiveApi::class.java)
        apiDetails = retrofit.create(InvoiceApi::class.java)

        findViewById<TextView>(R.id.tvLiveTitle).text = getString(R.string.lcls_title, classTitle)
        btnStartLive.setOnClickListener { startLive() }
        btnEndLive.setOnClickListener { promptEndLive() }
        btnCancelLive.setOnClickListener { promptCancelLive() }

        // نبودن session برای کلاس انتخاب‌شده یعنی «آماده‌ی شروع»؛ هرگز start خودکار نیست.
        when {
            liveSessionId > 0 -> resolveCurrentLive()
            courseId > 0 -> showPreStartUi()
            else -> resolveCurrentLive()
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        handler.removeCallbacks(timerRunnable)
        syncHandler.removeCallbacks(syncRunnable)
    }

    private fun showPreStartUi() {
        findViewById<View>(R.id.liveAttendanceIntro).visibility = View.GONE
        btnStartLive.visibility = View.VISIBLE
        btnStartLive.isEnabled = true
        btnEndLive.visibility = View.GONE
        btnCancelLive.visibility = View.GONE
        rv.visibility = View.GONE
        tvLiveIndicator.text = getString(R.string.lcls_not_started)
        tvStartedAt.text = getString(R.string.lcls_not_started_hint)
    }

    private fun activateLiveUi(savedRoster: Map<String, LiveStatusEntry> = emptyMap(), newSession: Boolean = false) {
        findViewById<View>(R.id.liveAttendanceIntro).visibility = View.VISIBLE
        btnStartLive.visibility = View.GONE
        btnEndLive.visibility = View.VISIBLE
        btnEndLive.isEnabled = false
        btnCancelLive.visibility = View.VISIBLE
        rv.visibility = View.VISIBLE
        updateElapsed()
        handler.removeCallbacks(timerRunnable)
        handler.post(timerRunnable)
        fetchStudents(savedRoster, newSession)
    }

    private fun startLive() {
        if (courseId <= 0 || liveSessionId > 0) return
        btnStartLive.isEnabled = false
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val response = api.startLive(courseId)
                CacheManager.clearByPrefix(this@LiveClassActivity, "today_summary_teacher_")
                withContext(Dispatchers.Main) {
                    liveSessionId = response.liveSessionId
                    maxMinutes = response.maxMinutes?.takeIf { it > 0 }
                    startedAtTs = response.startedAtTs ?: System.currentTimeMillis() / 1000
                    activateLiveUi(newSession = true)
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) {
                    btnStartLive.isEnabled = true
                    Toast.makeText(this@LiveClassActivity, getString(R.string.lcls_start_error, e.message), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun resolveCurrentLive() {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val cur = api.getCurrentLive(resumeId = liveSessionId.takeIf { it > 0 })
                withContext(Dispatchers.Main) {
                    if (cur != null) {
                        courseId = cur.courseId
                        liveSessionId = cur.liveSessionId
                        maxMinutes = cur.maxMinutes?.takeIf { it > 0 }
                        classTitle = cur.classTitle
                        startedAtTs = cur.startedAtTs ?: startedAtTs
                        findViewById<TextView>(R.id.tvLiveTitle).text = getString(R.string.lcls_title_fallback, classTitle.ifEmpty { cur.courseCode })
                        if (cur.status == PENDING_TEACHER_SHARE) {
                            showPendingShare(cur.pending_absences.orEmpty())
                        } else {
                            activateLiveUi(cur.roster.orEmpty())
                        }
                    } else {
                        Toast.makeText(this@LiveClassActivity, getString(R.string.lcls_none), Toast.LENGTH_SHORT).show()
                        finish()
                    }
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@LiveClassActivity, getString(R.string.lcls_fetch_error), Toast.LENGTH_SHORT).show()
                    finish()
                }
            }
        }
    }

    private fun fetchStudents(savedRoster: Map<String, LiveStatusEntry>, newSession: Boolean) {
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val response = apiDetails.getClassDetails(courseId)
                withContext(Dispatchers.Main) {
                    studentList = response.students.filterNot { it.is_suspended }
                    findViewById<TextView>(R.id.tvLiveClassIdentity).apply {
                        text = EnrollmentLabels.classIdentity(this@LiveClassActivity, response.course_info?.title ?: classTitle,
                            response.course_info?.code, response.teacher_name ?: studentList.firstOrNull()?.teacher_name)
                        visibility = View.VISIBLE
                    }
                    fixedTeacherShare = response.course_info?.teacher_session_total != null
                    studentList.forEach {
                        val saved = savedRoster[it.student_id.toString()]
                        statusMap[it.student_id] = saved?.status ?: "Present"
                        excusedMap[it.student_id] = saved?.excused ?: false
                    }
                    rv.adapter = LiveStudentAdapter(
                        studentList,
                        statusMap,
                        excusedMap,
                        onChanged = { scheduleSync() }
                    )
                    btnEndLive.isEnabled = studentList.isNotEmpty()
                    // A resume never overwrites the server's snapshot just because the UI loaded.
                    if (newSession && studentList.isNotEmpty()) pushSnapshot()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@LiveClassActivity, getString(R.string.lcls_list_error), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun updateElapsed() {
        val now = System.currentTimeMillis() / 1000
        val elapsedSec = (now - startedAtTs).coerceAtLeast(0)
        val mins = elapsedSec / 60
        tvLiveIndicator.text = getString(R.string.lcls_live_row, mins)
        tvStartedAt.text = getString(R.string.lcls_started, elapsedToHm(startedAtTs))
        findViewById<TextView>(R.id.tvLiveTimeBudget).apply {
            val limit = maxMinutes
            visibility = if (limit == null) View.GONE else View.VISIBLE
            if (limit != null) {
                val remaining = ((limit * 60L - elapsedSec).coerceAtLeast(0) + 59) / 60
                text = if (remaining == 0L) getString(R.string.live_time_limit_reached, limit)
                    else getString(R.string.live_time_budget, limit, remaining)
            }
        }
    }

    private fun elapsedToHm(ts: Long): String {
        val cal = java.util.Calendar.getInstance()
        cal.timeInMillis = ts * 1000
        return String.format(java.util.Locale.US, "%02d:%02d", cal.get(java.util.Calendar.HOUR_OF_DAY), cal.get(java.util.Calendar.MINUTE))
    }

    // همگام‌سازی پیشینه با سرور (Optimistic UI: محلی فوری، سرور با تاخیر)
    private fun scheduleSync() {
        syncHandler.removeCallbacks(syncRunnable)
        syncHandler.postDelayed(syncRunnable, 800)
    }

    private fun buildSnapshotPayload(): LiveStatusPayload {
        // ساخت snapshot روی ترد UI؛ HashMapها فقط از همین مسیر تغییر می‌کنند.
        val payloadItems = LinkedHashMap<String, LiveStatusEntry>()
        statusMap.forEach { (key, status) ->
            payloadItems[key.toString()] = LiveStatusEntry(status = status, excused = excusedMap[key] ?: false)
        }
        return LiveStatusPayload(items = payloadItems)
    }

    private fun pushSnapshot() {
        if (endingLive || liveSessionId <= 0) return
        if (syncInFlight.get()) {
            syncPending.set(true)
            return
        }
        val payload = buildSnapshotPayload()
        syncInFlight.set(true)
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                liveApiMutex.withLock {
                    api.saveLiveStatus(liveSessionId, payload)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                // شکست هم‌گام‌سازی نباید UI را قطع کند؛ صف دوباره تلاش می‌کند
            } finally {
                syncInFlight.set(false)
                if (syncPending.getAndSet(false)) {
                    withContext(Dispatchers.Main) { scheduleSync() }
                }
            }
        }
    }

    private fun promptCancelLive() {
        val dialog = redesignAlertDialog(this)
            .setTitle(getString(R.string.lcls_cancel_title))
            .setMessage(getString(R.string.lcls_cancel_msg))
            .setPositiveButton(getString(R.string.lcls_cancel_button)) { _, _ -> cancelLive() }
            .setNegativeButton(getString(R.string.common_no), null)
            .create()
        dialog.show()
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setTextColor(UiColors.resolve(this@LiveClassActivity, R.color.ds_danger_on_container))
    }

    private fun cancelLive() {
        if (liveSessionId <= 0) return
        endingLive = true
        syncPending.set(false)
        syncHandler.removeCallbacks(syncRunnable)
        btnCancelLive.isEnabled = false
        btnEndLive.isEnabled = false
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val response = liveApiMutex.withLock {
                    api.cancelLive(liveSessionId)
                }
                CacheManager.clearByPrefix(this@LiveClassActivity, "today_summary_teacher_")
                withContext(Dispatchers.Main) {
                    Toast.makeText(this@LiveClassActivity, response.message.ifEmpty { getString(R.string.lcls_cancel_done) }, Toast.LENGTH_LONG).show()
                    finish()
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) {
                    endingLive = false
                    btnCancelLive.isEnabled = true
                    btnEndLive.isEnabled = true
                    Toast.makeText(this@LiveClassActivity, getString(R.string.lcls_cancel_error, e.message), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun promptEndLive() {
        redesignAlertDialog(this)
            .setTitle(getString(R.string.lcls_end_title))
            .setMessage(getString(R.string.lcls_end_msg))
            .setPositiveButton(R.string.redesign_live_record_and_end) { _, _ -> endLive() }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
    }

    private fun showPendingShare(absences: List<TeacherShareAbsence>) {
        findViewById<View>(R.id.liveAttendanceIntro).visibility = View.GONE
        pendingAbsences = absences
        handler.removeCallbacks(timerRunnable)
        syncHandler.removeCallbacks(syncRunnable)
        btnStartLive.visibility = View.GONE
        btnCancelLive.visibility = View.GONE
        rv.visibility = View.GONE
        tvLiveIndicator.text = getString(R.string.teacher_share_live_pending)
        tvStartedAt.text = ""
        findViewById<View>(R.id.tvLiveTimeBudget).visibility = View.GONE
        btnEndLive.visibility = View.VISIBLE
        btnEndLive.text = getString(R.string.teacher_share_continue)
        btnEndLive.isEnabled = true
        btnEndLive.setOnClickListener { promptPendingShare() }
        promptPendingShare()
    }

    private fun promptPendingShare() {
        val absences = pendingAbsences ?: return
        if (endingLive) return
        showTeacherShareAbsences(this, absences) { selected -> endLive(selected) }
    }

    private fun endLive(selectedIds: List<Int>? = null) {
        if (endingLive) return
        endingLive = true
        btnEndLive.isEnabled = false
        btnCancelLive.isEnabled = false
        syncPending.set(false)
        syncHandler.removeCallbacks(syncRunnable)
        val finalPayload = if (pendingAbsences == null) buildSnapshotPayload() else null
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val res = liveApiMutex.withLock {
                    // Keep the legacy flush; fixed-price classes send the final snapshot in the end request itself.
                    if (!fixedTeacherShare && finalPayload != null) {
                        api.saveLiveStatus(liveSessionId, finalPayload)
                    }
                    api.endLive(liveSessionId, LiveEndPayload(items = finalPayload?.items, teacher_absence_ids = selectedIds))
                }
                CacheManager.clearByPrefix(this@LiveClassActivity, "today_summary_teacher_")
                withContext(Dispatchers.Main) {
                    if (res.needs_teacher_share == true) {
                        endingLive = false
                        showPendingShare(res.pending_absences.orEmpty())
                        return@withContext
                    }
                    // FIX (گروه۱/آیتم۱): «جلسهٔ این تاریخ قبلاً ثبت شده» دیگر ۴۰۹ نیست؛ سرور کلاس
                    // زنده را بسته و پیام گویا فرستاده ⇒ همان پیام را نشان می‌دهیم، نه «سهم معلم: ۰»
                    // (که پیش‌تر معلم را گمراه می‌کرد) و نه خطای خام.
                    if (res.duplicateDate == true) {
                        Toast.makeText(
                            this@LiveClassActivity,
                            getString(R.string.lcls_duplicate_msg, res.message),
                            Toast.LENGTH_LONG
                        ).show()
                        finish()
                        return@withContext
                    }
                    val teacherShare = res.details?.teacher_share ?: 0
                    val instShare = res.details?.institute_share ?: 0
                    Toast.makeText(
                        this@LiveClassActivity,
                        getString(R.string.lcls_done_msg, String.format("%,d", teacherShare), String.format("%,d", instShare)),
                        Toast.LENGTH_LONG
                    ).show()
                    finish()
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    endingLive = false
                    btnEndLive.isEnabled = true
                    btnCancelLive.isEnabled = true
                    Toast.makeText(this@LiveClassActivity, getString(R.string.lcls_end_error, e.message), Toast.LENGTH_SHORT).show()
                }
            }
        }
    }
}

// آداپتور لیست لحظه‌ای دانش‌آموزان
class LiveStudentAdapter(
    private val list: List<StudentItem>,
    private val statusMap: HashMap<Int, String>,
    private val excusedMap: HashMap<Int, Boolean>,
    private val onChanged: () -> Unit
) : RecyclerView.Adapter<LiveStudentAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val name: TextView = v.findViewById(R.id.tvLiveStName)
        val rg: RadioGroup = v.findViewById(R.id.rgLiveStatus)
        val rgExcused: RadioGroup = v.findViewById(R.id.rgLiveExcused)
        val rbUnexcused: RadioButton = v.findViewById(R.id.rbLiveUnexcused)
        val rbExcused: RadioButton = v.findViewById(R.id.rbLiveExcused)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_live_class_student, parent, false)
        return VH(v).also { holder ->
            arrangeAttendanceChoices(holder.rg, holder.rgExcused)
        }
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.name.text = item.student_name

        holder.name.setOnClickListener {
            val intent = android.content.Intent(holder.itemView.context, StudentProfileActivity::class.java)
            intent.putExtra("STUDENT_ID", item.student_id)
            holder.itemView.context.startActivity(intent)
        }

        holder.rg.setOnCheckedChangeListener(null)
        holder.rgExcused.setOnCheckedChangeListener(null)

        when (statusMap[item.student_id]) {
            "Present" -> { holder.rg.check(R.id.rbLivePresent); holder.rgExcused.visibility = View.GONE }
            "Absent" -> {
                holder.rg.check(R.id.rbLiveAbsent)
                holder.rgExcused.visibility = View.VISIBLE
                if (excusedMap[item.student_id] == true) holder.rgExcused.check(R.id.rbLiveExcused) else holder.rgExcused.check(R.id.rbLiveUnexcused)
            }
            "Late" -> { holder.rg.check(R.id.rbLiveLate); holder.rgExcused.visibility = View.GONE }
        }

        holder.rg.setOnCheckedChangeListener { _, checkedId ->
            val status = when (checkedId) {
                R.id.rbLivePresent -> "Present"
                R.id.rbLiveAbsent -> "Absent"
                else -> "Late"
            }
            statusMap[item.student_id] = status
            if (status == "Absent") {
                holder.rgExcused.visibility = View.VISIBLE
                excusedMap[item.student_id] = holder.rbExcused.isChecked
            } else {
                holder.rgExcused.visibility = View.GONE
                excusedMap[item.student_id] = false
            }
            onChanged()
        }

        holder.rgExcused.setOnCheckedChangeListener { _, checkedId ->
            excusedMap[item.student_id] = checkedId == R.id.rbLiveExcused
            onChanged()
        }
    }

    override fun getItemCount() = list.size
}
