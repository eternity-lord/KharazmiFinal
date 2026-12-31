package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.graphics.Typeface
import android.os.Bundle
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.StyleSpan
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.text.BidiFormatter
import androidx.core.text.TextDirectionHeuristicsCompat
import androidx.core.view.isVisible
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import java.text.NumberFormat
import java.util.Locale
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import retrofit2.HttpException
import retrofit2.http.GET
import retrofit2.http.Query

internal interface AttendanceClassPickerApi {
    @GET("attendance/class-picker")
    suspend fun search(
        @Query("teacher") teacher: String,
        @Query("student") student: String,
        @Query("grade") grade: String,
        @Query("offset") offset: Int,
        @Query("limit") limit: Int,
        @Query("active_only") activeOnly: Boolean,
    ): AttendancePickerResult
}

internal data class AttendancePickerResult(
    val grades: List<String>, val can_filter_teacher: Boolean,
    val classes: List<AttendancePickerClass>, val total: Int,
)
internal data class AttendancePickerClass(
    val id: Int, val title: String, val code: String, val grade: String, val teacher_name: String,
    val student_count: Int, val students: List<AttendancePickerStudent>?,
    val session_count: Int? = null, val attendance_taken_today: Boolean? = null,
)
internal data class AttendancePickerStudent(val name: String, val matches: Boolean)

class AttendanceClassPickerActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(AttendanceClassPickerApi::class.java) }
    private val numbers = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
    private lateinit var student: TextInputEditText
    private lateinit var teacher: TextInputEditText
    private lateinit var gradeButton: TextView
    private lateinit var status: TextView
    private lateinit var list: RecyclerView
    private val rows = Rows(::openAttendance) { canFilterTeacher == false }
    private val attendanceScreen = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        if (canFilterTeacher == false) load()
    }
    private var grade = ""
    private var grades = emptyList<String>()
    private var offset = 0
    private var total = 0
    private var request: Job? = null
    private var generation = 0
    private var suppressChanges = false
    private var canFilterTeacher: Boolean? = null
    private var teacherHasResults = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_attendance_class_picker)
        teacher = findViewById(R.id.pickerTeacher)
        student = findViewById(R.id.pickerStudent)
        gradeButton = findViewById(R.id.pickerGrade)
        status = findViewById(R.id.pickerStatus)
        list = findViewById<RecyclerView>(R.id.pickerClasses).apply {
            layoutManager = LinearLayoutManager(this@AttendanceClassPickerActivity)
            adapter = rows
        }
        grade = savedInstanceState?.getString("grade").orEmpty()
        offset = savedInstanceState?.getInt("offset") ?: 0
        teacher.isSaveEnabled = false
        student.isSaveEnabled = false
        canFilterTeacher = when (getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_ROLE", null)) {
            "admin", "secretary" -> true
            "teacher" -> false
            else -> null
        }
        teacherHasResults = savedInstanceState?.getBoolean("teacherHasResults") ?: false
        teacher.setText(savedInstanceState?.getString("teacher"))
        student.setText(savedInstanceState?.getString("student"))
        list.isSaveEnabled = false
        showPeopleFields()
        showGrade()
        findViewById<View>(R.id.pickerBack).setOnClickListener { finish() }
        findViewById<View>(R.id.pickerClear).setOnClickListener {
            hideKeyboard()
            suppressChanges = true
            teacher.text?.clear()
            student.text?.clear()
            suppressChanges = false
            teacherHasResults = false
            showPeopleFields()
            grade = ""
            showGrade()
            searchFromStart()
        }
        gradeButton.setOnClickListener {
            hideKeyboard()
            val options = listOf(getString(R.string.attendance_picker_all_grades)) + grades
            MaterialAlertDialogBuilder(this).setTitle(R.string.attendance_picker_grade_title)
                .setSingleChoiceItems(options.toTypedArray(), grades.indexOf(grade) + 1) { dialog, index ->
                    dialog.dismiss()
                    grade = grades.getOrNull(index - 1).orEmpty()
                    showGrade()
                    searchFromStart()
                }.setNegativeButton(R.string.common_cancel, null).show()
        }
        teacher.doAfterTextChanged {
            if (suppressChanges) return@doAfterTextChanged
            teacherHasResults = false
            suppressChanges = true
            student.text?.clear()
            suppressChanges = false
            showPeopleFields()
            searchFromStart(debounce = true)
        }
        student.doAfterTextChanged { if (!suppressChanges) searchFromStart(debounce = true) }
        listOf(teacher, student).forEach { field ->
            field.setOnEditorActionListener { _, action, _ ->
                if (action != EditorInfo.IME_ACTION_SEARCH) return@setOnEditorActionListener false
                hideKeyboard()
                searchFromStart()
                true
            }
        }
        findViewById<View>(R.id.pickerRetry).setOnClickListener { load() }
        findViewById<View>(R.id.pickerPrevious).setOnClickListener { page(-PAGE_SIZE) }
        findViewById<View>(R.id.pickerNext).setOnClickListener { page(PAGE_SIZE) }
        load()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString("grade", grade)
        outState.putString("teacher", teacher.text?.toString())
        outState.putString("student", student.text?.toString())
        outState.putInt("offset", offset)
        outState.putBoolean("teacherHasResults", teacherHasResults)
    }

    private fun peopleFilter() = ClassPeopleFilter(
        canFilterTeacher, teacher.text?.toString(), student.text?.toString(), teacherHasResults,
    )

    private fun showPeopleFields() {
        findViewById<TextInputLayout>(R.id.pickerTeacherField).apply {
            isVisible = canFilterTeacher == true
            helperText = if (isVisible && !peopleFilter().showStudent) getString(R.string.class_people_teacher_first) else null
        }
        findViewById<View>(R.id.pickerStudentField).isVisible = peopleFilter().showStudent
    }

    private fun showGrade() {
        gradeButton.text = getString(R.string.attendance_picker_grade, grade.ifBlank {
            getString(R.string.attendance_picker_all_grades)
        })
    }

    private fun hideKeyboard() {
        currentFocus?.let {
            (getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(it.windowToken, 0)
            it.clearFocus()
        }
    }

    private fun searchFromStart(debounce: Boolean = false) {
        offset = 0
        load(debounce)
    }

    private fun page(delta: Int) {
        val next = offset + delta
        if (next !in 0 until total) return
        hideKeyboard()
        offset = next
        load()
    }

    private fun showPageButtons(show: Boolean) {
        findViewById<View>(R.id.pickerPages).isVisible = show && total > PAGE_SIZE
        findViewById<View>(R.id.pickerPrevious).isEnabled = offset > 0
        findViewById<View>(R.id.pickerNext).isEnabled = offset + PAGE_SIZE < total
    }

    private fun load(debounce: Boolean = false) {
        request?.cancel()
        val version = ++generation
        val people = peopleFilter()
        val teacherFilter = people.teacher.orEmpty()
        val studentFilter = people.student.orEmpty()
        val currentGrade = grade
        val currentOffset = offset
        // Prevent a stale card from being selected while an earlier result is being replaced.
        list.isVisible = false
        gradeButton.isEnabled = grades.isNotEmpty()
        findViewById<View>(R.id.pickerRetry).isVisible = false
        showPageButtons(false)
        status.setText(R.string.attendance_picker_loading)
        request = lifecycleScope.launch {
            try {
                if (debounce) delay(300)
                val response = api.search(teacherFilter, studentFilter, currentGrade, currentOffset, PAGE_SIZE, people.activeOnly)
                if (version != generation) return@launch
                canFilterTeacher = response.can_filter_teacher
                if (teacherFilter.isNotEmpty() && response.total > 0) teacherHasResults = true
                showPeopleFields()
                val currentPeople = peopleFilter()
                if (people.teacher != currentPeople.teacher || people.student != currentPeople.student) {
                    searchFromStart()
                    return@launch
                }
                grades = response.grades
                gradeButton.isEnabled = grades.isNotEmpty()
                total = response.total
                if (currentOffset > 0 && response.classes.isEmpty()) {
                    searchFromStart()
                    return@launch
                }
                if (response.classes.isEmpty()) {
                    status.setText(if (teacherFilter.isNotEmpty() || studentFilter.isNotEmpty() || currentGrade.isNotEmpty()) {
                        R.string.attendance_picker_no_match
                    } else R.string.attendance_classes_empty)
                } else {
                    status.text = getString(R.string.attendance_picker_results, numbers.format(total))
                }
                rows.submitList(response.classes) {
                    if (version != generation) return@submitList
                    list.scrollToPosition(0)
                    list.isVisible = response.classes.isNotEmpty()
                }
                showPageButtons(true)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                val code = (failure as? HttpException)?.code()
                status.setText(when (code) {
                    401 -> R.string.attendance_unauthorized
                    403 -> R.string.attendance_no_permission
                    404 -> R.string.attendance_picker_old_server
                    else -> R.string.attendance_class_list_error
                })
                findViewById<View>(R.id.pickerRetry).isVisible = code !in setOf(401, 403, 404)
            }
        }
    }

    private fun openAttendance(row: AttendancePickerClass) {
        if (!list.isVisible) return
        hideKeyboard()
        attendanceScreen.launch(Intent(this, AttendanceActivity::class.java).apply {
            putExtra("TARGET_COURSE_ID", row.id)
            putExtra("TARGET_COURSE_NAME", row.title.ifBlank { getString(R.string.attendance_class_without_title) })
        })
    }

    internal class Rows(
        private val open: (AttendancePickerClass) -> Unit,
        private val teacherView: () -> Boolean,
    ) :
        ListAdapter<AttendancePickerClass, Rows.Holder>(object : DiffUtil.ItemCallback<AttendancePickerClass>() {
            override fun areItemsTheSame(old: AttendancePickerClass, new: AttendancePickerClass) = old.id == new.id
            override fun areContentsTheSame(old: AttendancePickerClass, new: AttendancePickerClass) = old == new
        }) {
        private val numbers = NumberFormat.getIntegerInstance(Locale.forLanguageTag("fa-IR"))
        private val bidi = BidiFormatter.getInstance(true)
        class Holder(view: View) : RecyclerView.ViewHolder(view) {
            val title: TextView = view.findViewById(R.id.pickerRowTitle)
            val meta: TextView = view.findViewById(R.id.pickerRowMeta)
            val teacher: TextView = view.findViewById(R.id.pickerRowTeacher)
            val sessions: TextView = view.findViewById(R.id.pickerRowSessions)
            val attendanceToday: TextView = view.findViewById(R.id.pickerRowAttendanceToday)
            val roster: TextView = view.findViewById(R.id.pickerRowRoster)
            val open: TextView = view.findViewById(R.id.pickerRowOpen)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): Holder = Holder(
            LayoutInflater.from(parent.context).inflate(R.layout.item_attendance_picker_class, parent, false),
        )

        override fun onBindViewHolder(holder: Holder, position: Int) {
            val row = getItem(position)
            val context = holder.itemView.context
            val title = row.title.ifBlank { context.getString(R.string.attendance_class_without_title) }
            holder.title.text = title
            val code = bidi.unicodeWrap(row.code.ifBlank { "—" }, TextDirectionHeuristicsCompat.LTR)
            holder.meta.text = listOfNotNull(
                context.getString(R.string.today_attendance_code, code), row.grade.takeIf { it.isNotBlank() },
                context.getString(R.string.today_attendance_people, numbers.format(row.student_count)),
            ).joinToString(context.getString(R.string.today_attendance_meta_separator))
            val isTeacher = teacherView()
            holder.teacher.isVisible = !isTeacher
            holder.teacher.text = if (isTeacher) null else context.getString(R.string.attendance_picker_teacher, row.teacher_name)
            holder.sessions.isVisible = isTeacher
            holder.attendanceToday.isVisible = isTeacher
            if (isTeacher) {
                holder.sessions.text = context.getString(R.string.attendance_picker_session_count,
                    row.session_count?.let { numbers.format(it) } ?: "—")
                holder.attendanceToday.setText(when (row.attendance_taken_today) {
                    true -> R.string.attendance_picker_today_recorded
                    false -> R.string.attendance_picker_today_not_recorded
                    null -> R.string.attendance_picker_today_unknown
                })
            }
            holder.roster.isVisible = isTeacher || row.students != null
            holder.roster.text = row.students?.let { roster ->
                if (roster.isEmpty()) context.getString(R.string.attendance_picker_empty_roster)
                else SpannableStringBuilder().apply {
                    append(context.getString(R.string.attendance_picker_roster))
                    roster.forEach { member ->
                        append('\n')
                        val start = length
                        append(context.getString(if (member.matches) R.string.attendance_picker_matching_name
                            else R.string.attendance_picker_name, member.name))
                        if (member.matches) setSpan(StyleSpan(Typeface.BOLD), start, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                    }
                }
            } ?: if (isTeacher) context.getString(R.string.attendance_picker_roster_unavailable) else null
            holder.open.contentDescription = context.getString(R.string.attendance_picker_open_named, title, code)
            holder.open.setOnClickListener {
                val current = holder.adapterPosition
                if (current != RecyclerView.NO_POSITION) open(getItem(current))
            }
        }
    }

    private companion object { const val PAGE_SIZE = 12 }
}
