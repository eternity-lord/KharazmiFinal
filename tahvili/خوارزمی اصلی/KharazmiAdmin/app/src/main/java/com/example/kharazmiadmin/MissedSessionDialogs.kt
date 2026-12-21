package com.example.kharazmiadmin

import android.view.View
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import ir.hamsaa.persiandatepicker.PersianDatePickerDialog
import ir.hamsaa.persiandatepicker.api.PersianPickerDate
import ir.hamsaa.persiandatepicker.api.PersianPickerListener
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query
import java.util.Calendar
import java.util.TimeZone

internal data class DateCorrectionRequest(val original_date: String, val date: String)
internal data class DateCorrectionResult(val date: String, val message: String)
internal data class MissedClass(val id: Int, val title: String, val code: String?)
internal data class MissedRoster(val date: String, val students: List<MissedStudent>, val fixed_teacher: Boolean)
internal data class MissedStudent(val student_id: Int, val enrollment_id: Int, val name: String, val student_code: Int?, val eligibility: String)
internal data class MissedRequest(val course_id: Int, val date: String, val items: List<SessionItem>,
                                 val enrollment_ids: List<Int>, val teacher_absence_ids: List<Int>?)
internal data class MissedReply(val message: String)
internal data class MissedReviewItem(val student_id: Int, val status: String, val excused: Boolean, val name: String, val eligibility: String)
internal data class MissedCharge(val student_id: Int, val teacher: Long, val institute: Long,
                                val teacher_credit: Long, val institute_credit: Long)
internal data class MissedDecision(val approve: Boolean, val confirm_tariffs: Boolean = false, val charges: List<MissedCharge>? = null)
internal data class MissedReview(val request_id: Int, val course_id: Int, val course_title: String, val date: String,
                                val requester_name: String, val submitted_at: String, val status: String, val items: List<MissedReviewItem>,
                                val charges: List<MissedCharge>, val quote_error: String?, val rate_source: String?)

internal interface MissedSessionApi {
    @GET("attendance/missed_session/classes")
    suspend fun classes(): List<MissedClass>
    @GET("attendance/missed_session/classes/{course_id}/roster")
    suspend fun roster(@Path("course_id") courseId: Int, @Query("date") date: String): MissedRoster
    @POST("attendance/missed_session/requests")
    suspend fun send(@Body request: MissedRequest): MissedReply
    @GET("admin/missed_session_requests/{request_id}")
    suspend fun review(@Path("request_id") requestId: Int): MissedReview
    @POST("admin/missed_session_requests/{request_id}/decision")
    suspend fun decide(@Path("request_id") requestId: Int, @Body decision: MissedDecision): MissedReply
    @PUT("attendance/session/{session_code}/date")
    suspend fun correctDate(@Path("session_code") code: Int, @Body request: DateCorrectionRequest): DateCorrectionResult
}

internal class MissedSessionDialogs(private val screen: AppCompatActivity) {
    private val api = RetrofitClient.getInstance(screen).create(MissedSessionApi::class.java)
    private fun builder() = AlertDialog.Builder(screen)
    private fun toast(text: String) = Toast.makeText(screen, text, Toast.LENGTH_LONG).show()
    private fun text(key: Int, vararg args: Any) = screen.getString(key, *args)

    private fun run(work: suspend () -> Unit) = screen.lifecycleScope.launch {
        try { work() } catch (e: CancellationException) { throw e } catch (e: Exception) {
            val detail = (e as? HttpException)?.let {
                runCatching { JSONObject(it.response()?.errorBody()?.string().orEmpty()).optString("detail") }.getOrNull()
            }
            toast(detail?.takeIf { it.isNotBlank() && !it.startsWith("[") } ?: text(R.string.missed_error))
        }
    }

    private fun pickDate(original: String? = null, selected: (String) -> Unit) {
        val today = JalaliUtils.todayJalaliString(TimeZone.getTimeZone("Asia/Tehran")).split('/').map { it.toInt() }
        val originalDate = JalaliUtils.parseProjectDate(original)
        val initial = originalDate?.let {
            val (year, month, day) = JalaliUtils.gregorianToJalali(
                it.get(Calendar.YEAR), it.get(Calendar.MONTH) + 1, it.get(Calendar.DAY_OF_MONTH),
            )
            listOf(year, month, day).takeIf { year in 1300..today[0] }
        } ?: today
        PersianDatePickerDialog(screen)
            .setPositiveButtonString(text(R.string.common_yes))
            .setNegativeButton(text(R.string.common_cancel))
            .setMinYear(1300)
            .setMaxYear(today[0])
            .setInitDate(initial[0], initial[1], initial[2])
            .setListener(object : PersianPickerListener {
                override fun onDateSelected(date: PersianPickerDate?) {
                    if (date != null) selected(JalaliUtils.formatJalali(date.persianYear, date.persianMonth, date.persianDay))
                }
                override fun onDismissed() = Unit
            }).show()
    }

    fun changeDate(code: Int, original: String, done: (String) -> Unit) = pickDate(original) { date ->
        if (date != original) {
            builder().setTitle(R.string.missed_change_date)
                .setMessage(text(R.string.missed_change_confirm, original, date))
                .setNegativeButton(R.string.common_cancel, null)
                .setPositiveButton(R.string.common_yes) { _, _ ->
                    run { val reply = api.correctDate(code, DateCorrectionRequest(original, date)); done(reply.date); toast(reply.message) }
                }.show()
        }
    }

    fun start() = run {
        val courses = api.classes()
        if (courses.isEmpty()) { toast(text(R.string.missed_no_classes)); return@run }
        val labels = courses.map { "${it.title} (${it.code ?: it.id})" }.toTypedArray()
        builder().setTitle(R.string.missed_class)
            .setItems(labels) { _, which ->
                val course = courses[which]
                pickDate { day -> run { chooseRoster(course, api.roster(course.id, day)) } }
            }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun chooseRoster(course: MissedClass, roster: MissedRoster) {
        val students = roster.students
        if (students.isEmpty()) { toast(text(R.string.missed_no_roster)); return }
        val checked = BooleanArray(students.size) { students[it].eligibility == "eligible" }
        val labels = students.map {
            val name = if (it.student_code != null) "${it.name} (${it.student_code})" else it.name
            val status = when (it.eligibility) {
                "later" -> R.string.missed_later
                "archived" -> R.string.missed_archived
                "unverified" -> R.string.missed_unverified
                else -> 0
            }
            if (status == 0) name else "$name — ${text(status)}"
        }.toTypedArray()
        val dialog = builder().setTitle(text(R.string.missed_roster, roster.date))
            .setMultiChoiceItems(labels, checked) { clicked, which, selected ->
                when (students[which].eligibility) {
                    "later", "archived" -> {
                        checked[which] = false
                        (clicked as AlertDialog).listView.setItemChecked(which, false)
                        toast(labels[which])
                    }
                    else -> checked[which] = selected
                }
            }.setNegativeButton(R.string.common_cancel, null).setPositiveButton(R.string.missed_continue, null).create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                val chosen = students.filterIndexed { index, _ -> checked[index] }
                if (chosen.isEmpty()) toast(text(R.string.missed_no_roster))
                else { dialog.dismiss(); takeAttendance(course, roster, chosen) }
            }
        }
        dialog.show()
    }

    private fun takeAttendance(course: MissedClass, roster: MissedRoster, students: List<MissedStudent>) {
        val states = mutableMapOf<Int, SessionItem>()
        val labels = intArrayOf(R.string.missed_present, R.string.missed_late, R.string.missed_absent, R.string.missed_excused)
        val status = arrayOf("Present", "Late", "Absent", "Absent")
        val rows = LinearLayout(screen).apply { orientation = LinearLayout.VERTICAL }
        students.forEach { student ->
            val button = com.google.android.material.button.MaterialButton(screen)
            button.text = text(R.string.missed_student_state, student.name, text(R.string.missed_unset))
            button.setOnClickListener {
                builder().setTitle(student.name).setItems(labels.map { text(it) }.toTypedArray()) { _, which ->
                    states[student.student_id] = SessionItem(student.student_id, status[which], which == 3)
                    button.text = text(R.string.missed_student_state, student.name, text(labels[which]))
                }.setNegativeButton(R.string.common_cancel, null).show()
            }
            rows.addView(button)
        }
        val dialog = builder().setTitle(text(R.string.missed_teacher_attendance, roster.date)).setView(scroll(rows))
            .setPositiveButton(R.string.missed_send, null).setNegativeButton(R.string.common_cancel, null).create()
        dialog.setOnShowListener {
            val send = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
            send.setOnClickListener {
                if (states.size != students.size) { toast(text(R.string.missed_incomplete)); return@setOnClickListener }
                val items = students.map { states.getValue(it.student_id) }
                val names = students.associate { it.student_id to it.name }
                val absences = items.filter { it.status == "Absent" }.map {
                    TeacherShareAbsence(it.student_id, names.getValue(it.student_id), it.excused)
                }
                val sendWith: (List<Int>?) -> Unit = { absenceIds ->
                    send.isEnabled = false
                    run {
                        try {
                            val reply = api.send(MissedRequest(course.id, roster.date, items, students.map { it.enrollment_id }, absenceIds))
                            dialog.dismiss()
                            toast(reply.message)
                        } finally { send.isEnabled = true }
                    }
                }
                if (roster.fixed_teacher && absences.isNotEmpty()) {
                    showTeacherShareAbsences(screen, absences, emptySet()) { sendWith(it) }
                } else sendWith(if (roster.fixed_teacher) emptyList() else null)
            }
        }
        dialog.show()
    }

    private fun scroll(view: View) = ScrollView(screen).apply {
        val pad = (16 * resources.displayMetrics.density).toInt()
        setPadding(pad, pad, pad, pad)
        addView(view)
    }

    private fun itemStatus(item: MissedReviewItem) = text(when (item.status) {
        "Present" -> R.string.missed_present
        "Late" -> R.string.missed_late
        else -> if (item.excused) R.string.missed_excused else R.string.missed_absent
    })

    fun review(requestId: Int, done: () -> Unit) = run {
        val row = api.review(requestId)
        val pending = row.status == "pending"
        val amounts = row.charges.associateBy { it.student_id }
        val message = buildString {
            appendLine(text(R.string.missed_review_header, row.course_title, row.date, row.requester_name, row.submitted_at))
            appendLine()
            for (item in row.items) {
                appendLine(text(R.string.missed_student_state, item.name, itemStatus(item)))
                if (item.eligibility == "unverified") appendLine(text(R.string.missed_unverified))
                amounts[item.student_id]?.let {
                    appendLine(text(R.string.missed_preview_money, it.teacher, it.institute, it.teacher_credit, it.institute_credit))
                }
            }
            appendLine()
            when {
                !pending -> append(text(if (row.status == "approved") R.string.missed_approved else R.string.missed_rejected))
                row.quote_error != null -> append(row.quote_error)
                else -> {
                    appendLine(text(R.string.missed_preview_total, row.charges.sumOf { it.teacher }, row.charges.sumOf { it.institute }))
                    append(text(if (row.rate_source == "historical") R.string.missed_verify_institute else R.string.missed_verify_tariffs))
                }
            }
        }
        val preview = TextView(screen).apply { text = message; textSize = 16f; textDirection = View.TEXT_DIRECTION_LOCALE }
        val dialog = builder().setTitle(R.string.missed_review).setView(scroll(preview)).setNegativeButton(R.string.common_cancel, null)
        if (pending) {
            if (row.quote_error == null && row.charges.isNotEmpty()) dialog.setPositiveButton(R.string.missed_approve) { _, _ ->
                decide(row, true, done)
            }
            dialog.setNeutralButton(R.string.missed_reject) { _, _ ->
                builder().setTitle(R.string.missed_reject).setMessage(R.string.missed_reject_confirm)
                    .setPositiveButton(R.string.common_yes) { _, _ -> decide(row, false, done) }
                    .setNegativeButton(R.string.common_cancel, null).show()
            }
        }
        dialog.show()
    }

    private fun decide(row: MissedReview, approve: Boolean, done: () -> Unit) = run {
        val reply = api.decide(row.request_id, MissedDecision(approve, approve, if (approve) row.charges else null))
        if (approve) {
            CacheManager.clear(screen, "class_report_${row.course_id}")
            CacheManager.clear(screen, "class_students_full_${row.course_id}")
        }
        toast(reply.message)
        done()
    }
}
