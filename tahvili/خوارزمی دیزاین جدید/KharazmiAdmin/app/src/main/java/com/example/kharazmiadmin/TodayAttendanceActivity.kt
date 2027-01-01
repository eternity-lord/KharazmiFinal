package com.example.kharazmiadmin

import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.text.BidiFormatter
import androidx.core.text.TextDirectionHeuristicsCompat
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.appbar.MaterialToolbar
import java.text.NumberFormat
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import retrofit2.http.GET

interface TodayAttendanceApi {
    @GET("admin/attendance/today")
    suspend fun todayAttendance(): TodayAttendanceResponse

    @GET("teachers/me/attendance/today")
    suspend fun ownTodayAttendance(): TodayAttendanceResponse
}

data class TodayAttendanceResponse(val date: String, val teachers: List<TodayAttendanceTeacher>)
data class TodayAttendanceTeacher(val teacher_name: String, val classes: List<TodayAttendanceClass>)
data class TodayAttendanceClass(
    val course_id: Int,
    val course_title: String,
    val course_code: String,
    val class_gender: String? = null,
    val student_count: Int? = null,
) {
    internal fun genderLabelRes(): Int? = when (class_gender) {
        "female" -> R.string.today_attendance_female
        "male" -> R.string.today_attendance_male
        else -> null
    }
}

class TodayAttendanceActivity : BaseActivity() {
    companion object {
        internal const val EXTRA_OWN_CLASSES = "com.example.kharazmiadmin.TODAY_ATTENDANCE_OWN_CLASSES"
    }

    private val api by lazy { RetrofitClient.getInstance(this).create(TodayAttendanceApi::class.java) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_today_attendance)
        val ownClasses = intent.getBooleanExtra(EXTRA_OWN_CLASSES, false)
        findViewById<MaterialToolbar>(R.id.todayAttendanceToolbar).setNavigationOnClickListener { finish() }
        val list = findViewById<RecyclerView>(R.id.todayAttendanceList)
        val date = findViewById<TextView>(R.id.todayAttendanceDate)
        val state = findViewById<TextView>(R.id.todayAttendanceState)
        val refresh = findViewById<View>(R.id.todayAttendanceRefresh)
        val progress = findViewById<View>(R.id.todayAttendanceProgress)
        list.layoutManager = LinearLayoutManager(this)

        fun load() {
            refresh.isEnabled = false
            progress.isVisible = true
            state.isVisible = false
            list.adapter = null
            date.isVisible = false
            lifecycleScope.launch {
                try {
                    val result = if (ownClasses) api.ownTodayAttendance() else api.todayAttendance()
                    date.text = getString(R.string.today_attendance_date, result.date)
                    date.isVisible = true
                    val rows = result.teachers.flatMap { group ->
                        listOf(Row.Teacher(group.teacher_name, group.classes.size)) + group.classes.map { Row.ClassEntry(it) }
                    }
                    list.adapter = AttendanceAdapter(rows) { course ->
                        startActivity(Intent(this@TodayAttendanceActivity, ClassDetailActivity::class.java).apply {
                            putExtra("CLASS_ID", course.course_id)
                        })
                    }
                    if (rows.isEmpty()) {
                        state.setText(R.string.today_attendance_empty)
                        state.isVisible = true
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (failure: Exception) {
                    state.setText(when ((failure as? HttpException)?.code()) {
                        403 -> R.string.common_no_access
                        404 -> R.string.today_attendance_old_server
                        else -> R.string.today_attendance_error
                    })
                    state.isVisible = true
                } finally {
                    progress.isVisible = false
                    refresh.isEnabled = true
                }
            }
        }
        refresh.setOnClickListener { load() }
        load()
    }

    private sealed interface Row {
        data class Teacher(val name: String, val classCount: Int) : Row
        data class ClassEntry(val course: TodayAttendanceClass) : Row
    }

    private class AttendanceAdapter(private val rows: List<Row>, private val open: (TodayAttendanceClass) -> Unit) :
        RecyclerView.Adapter<AttendanceAdapter.Holder>() {
        private val numbers = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
        private val bidi = BidiFormatter.getInstance(true)

        class Holder(item: View) : RecyclerView.ViewHolder(item)

        override fun getItemCount() = rows.size
        override fun getItemViewType(position: Int) = when (rows[position]) {
            is Row.Teacher -> R.layout.item_today_attendance_teacher
            is Row.ClassEntry -> R.layout.item_today_attendance_class
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): Holder =
            Holder(LayoutInflater.from(parent.context).inflate(viewType, parent, false))

        override fun onBindViewHolder(holder: Holder, position: Int) {
            val view = holder.itemView
            val context = view.context
            when (val row = rows[position]) {
                is Row.Teacher -> (view as TextView).text = context.getString(
                    R.string.today_attendance_teacher, row.name, numbers.format(row.classCount),
                )
                is Row.ClassEntry -> {
                    view.findViewById<TextView>(R.id.todayAttendanceClassTitle).text =
                        row.course.course_title.ifBlank { context.getString(R.string.today_attendance_untitled) }
                    val code = bidi.unicodeWrap(row.course.course_code.ifBlank { "—" }, TextDirectionHeuristicsCompat.LTR)
                    val metadata = listOfNotNull(
                        context.getString(R.string.today_attendance_code, code),
                        row.course.genderLabelRes()?.let { context.getString(it) },
                        row.course.student_count?.let { context.getString(R.string.today_attendance_people, numbers.format(it)) },
                    )
                    view.findViewById<TextView>(R.id.todayAttendanceClassCode).text =
                        metadata.joinToString(context.getString(R.string.today_attendance_meta_separator))
                    view.setOnClickListener { open(row.course) }
                }
            }
        }
    }
}
