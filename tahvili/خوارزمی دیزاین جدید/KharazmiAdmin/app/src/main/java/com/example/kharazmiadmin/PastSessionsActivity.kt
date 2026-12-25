package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.ArrayAdapter
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.appbar.MaterialToolbar
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import com.google.android.material.snackbar.Snackbar
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

/** One workspace for search, existing-session actions, and submitting a missed session. */
class PastSessionsActivity : BaseActivity() {
    companion object {
        private const val EXTRA_COURSE_ID = "past_sessions_course_id"
        private const val EXTRA_COURSE_TITLE = "past_sessions_course_title"
        private const val EXTRA_COURSE_CODE = "past_sessions_course_code"

        fun forClass(context: Context, courseId: Int, title: String?, code: String?): Intent =
            Intent(context, PastSessionsActivity::class.java).apply {
                putExtra(EXTRA_COURSE_ID, courseId)
                putExtra(EXTRA_COURSE_TITLE, title)
                putExtra(EXTRA_COURSE_CODE, code)
            }
    }

    private val scopedCourseId by lazy { intent.getIntExtra(EXTRA_COURSE_ID, 0).takeIf { it > 0 } }
    private val scopedCourseCode by lazy { intent.getStringExtra(EXTRA_COURSE_CODE) }

    private val lookup by lazy { RetrofitClient.getInstance(this).create(SessionDeletionApi::class.java) }
    private val missed by lazy { RetrofitClient.getInstance(this).create(MissedSessionApi::class.java) }
    private lateinit var toolbar: MaterialToolbar
    private lateinit var query: TextInputEditText
    private lateinit var content: LinearLayout
    private lateinit var next: MaterialButton
    private var task: Job? = null
    private var generation = 0
    private var step = 0
    private var result: PastSessionSearch? = null
    private var selectedStudent: PastSessionStudent? = null
    private var course: MissedClass? = null
    private var roster: MissedRoster? = null
    private var members: List<MissedStudent> = emptyList()
    private val status = mutableMapOf<Int, Int>()
    private val statusLabels = intArrayOf(R.string.missed_unset, R.string.missed_present, R.string.missed_late,
        R.string.missed_absent, R.string.missed_excused)
    private val statusCodes = arrayOf("", "Present", "Late", "Absent", "Absent")
    private var lastQuery = ""
    private var submitting = false
    private val editor = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { refresh() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_past_sessions)
        toolbar = findViewById(R.id.psToolbar)
        query = findViewById(R.id.psQuery)
        content = findViewById(R.id.psContent)
        next = findViewById(R.id.psNext)
        toolbar.setNavigationOnClickListener { goBack() }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() = goBack()
        })
        findViewById<MaterialButton>(R.id.psSearch).setOnClickListener { search() }
        findViewById<MaterialButton>(R.id.psMissed).setOnClickListener { startMissed() }
        query.setOnEditorActionListener { _, action, _ ->
            if (action == EditorInfo.IME_ACTION_SEARCH) { search(); true } else false
        }
        val credentials = getSharedPreferences("UserCreds", MODE_PRIVATE)
        val isAdmin = credentials.getString("USER_ROLE", null) == "admin" &&
            credentials.getString("USER_SUB_ROLE", null) == "admin"
        findViewById<MaterialButton>(R.id.psSessionReport).apply {
            val courseId = scopedCourseId
            isVisible = courseId != null || isAdmin
            if (courseId != null) {
                setText(R.string.screens_class_session_report)
                setOnClickListener {
                    startActivity(Intent(this@PastSessionsActivity, SessionHistoryActivity::class.java).apply {
                        putExtra("CLASS_ID", courseId)
                    })
                }
            } else if (isAdmin) {
                setText(R.string.redesign_admin_history_title)
                setOnClickListener {
                    startActivity(Intent(this@PastSessionsActivity, AdminSessionHistoryActivity::class.java))
                }
            }
        }
        lastQuery = savedInstanceState?.getString("query").orEmpty()
        query.setText(lastQuery)
        if (scopedCourseId != null) {
            findViewById<View>(R.id.psSearchBox).isVisible = false
            findViewById<View>(R.id.psSearch).isVisible = false
            loadClassSessions()
        } else if (lastQuery.isNotBlank()) search() else renderSearch()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString("query", query.text?.toString())
        super.onSaveInstanceState(outState)
    }

    private fun frame(stage: Int, title: Int) {
        step = stage
        toolbar.setTitle(title)
        findViewById<View>(R.id.psSearchPanel).isVisible = stage == 0
        findViewById<View>(R.id.psFooter).isVisible = false
        content.removeAllViews()
        findViewById<ScrollView>(R.id.psScroll).scrollTo(0, 0)
    }

    private fun TextView.paint(primary: Boolean) {
        setTextColor(UiColors.resolve(this@PastSessionsActivity, if (primary) R.color.ds_text_primary else R.color.ds_text_secondary))
    }

    private fun dp(size: Int) = (size * resources.displayMetrics.density).toInt()

    private fun line(value: CharSequence, title: Boolean = false, root: LinearLayout = content) = TextView(this).apply {
        text = value
        textSize = if (title) 19f else 15f
        paint(title)
        setPadding(0, dp(4), 0, dp(5))
        if (title) setTypeface(typeface, android.graphics.Typeface.BOLD)
        root.addView(this)
    }

    private fun card(title: String, detail: String? = null): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(10), dp(14), dp(10))
        }
        val tile = MaterialCardView(this).apply {
            setCardBackgroundColor(UiColors.resolve(this@PastSessionsActivity, R.color.ds_bg_surface))
            radius = dp(16).toFloat()
            cardElevation = 0f
            addView(box)
        }
        content.addView(tile, LinearLayout.LayoutParams(-1, -2).also { it.bottomMargin = dp(8) })
        line(title, true, box)
        detail?.let { line(it, root = box) }
        return box
    }

    private fun action(label: Int, parent: LinearLayout = content, click: () -> Unit) = MaterialButton(this).apply {
        setText(label)
        minHeight = dp(48)
        setOnClickListener { click() }
        parent.addView(this, LinearLayout.LayoutParams(-1, -2))
    }

    private fun footer(label: Int, click: () -> Unit) {
        next.setText(label)
        next.setOnClickListener { click() }
        next.isEnabled = task?.isActive != true
        findViewById<View>(R.id.psFooter).isVisible = true
    }

    private fun stopWork() {
        generation++
        task?.cancel()
        task = null
        busy(false)
    }

    private fun busy(active: Boolean) {
        findViewById<View>(R.id.psLoading).isVisible = active
        findViewById<View>(R.id.psSearch).isEnabled = !active
        next.isEnabled = !active
    }

    private fun <T> load(error: (String) -> Unit, work: suspend () -> T, complete: (T) -> Unit) {
        stopWork()
        val token = generation
        busy(true)
        task = lifecycleScope.launch {
            try {
                val data = work()
                if (token == generation) complete(data)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val detail = (e as? HttpException)?.let {
                    runCatching { JSONObject(it.response()?.errorBody()?.string().orEmpty()).optString("detail") }.getOrNull()
                }
                if (token == generation) error(detail?.takeIf { it.isNotBlank() && !it.startsWith("[") }
                    ?: getString(R.string.missed_error))
            } finally {
                if (token == generation) busy(false)
            }
        }
    }

    private fun search() {
        val term = query.text?.toString().orEmpty().trim()
        val input = findViewById<TextInputLayout>(R.id.psSearchBox)
        input.error = if (term.isBlank()) getString(R.string.ps_enter_query) else null
        if (term.isBlank()) return
        hideKeyboard()
        lastQuery = term
        result = null
        selectedStudent = null
        frame(0, R.string.main_edit_session_title)
        load({ showError(it) { search() } }, { lookup.search(term) }) {
            result = it
            renderSearch()
        }
    }

    private fun loadClassSessions() {
        val id = scopedCourseId ?: return
        frame(0, R.string.cdetail_edit_attendance)
        load({ showError(it) { loadClassSessions() } }, { lookup.search(scopedCourseCode ?: id.toString(), id) }) { data ->
            // Older servers can ignore course_id or return a colliding session code; never show another class.
            val rows = (data.sessions + listOfNotNull(data.exact_session))
                .filter { it.course_id == id }.distinctBy { it.session_id }
            val sample = rows.firstOrNull()
            val title = intent.getStringExtra(EXTRA_COURSE_TITLE) ?: sample?.course_title
            val code = scopedCourseCode ?: sample?.course_code
            if (title != null || code != null) line(EnrollmentLabels.classTitle(this, title, code), true)
            if (rows.isEmpty()) line(getString(R.string.ps_class_empty))
            showSessions(rows, data.can_delete_directly)
            if (data.truncated) line(getString(R.string.ps_only_recent))
        }
    }

    private fun renderSearch() {
        frame(0, R.string.main_edit_session_title)
        val current = result ?: run { line(getString(R.string.ps_start_hint)); return }
        if (current.students.isEmpty() && current.sessions.isEmpty() && current.exact_session == null) {
            line(getString(R.string.ps_results_empty))
        }
        current.exact_session?.let { row ->
            line(getString(R.string.ps_exact_session), true)
            showSessions(listOf(row), current.can_delete_directly)
        }
        if (current.sessions.isNotEmpty()) {
            line(getString(R.string.ps_sessions), true)
            showSessions(current.sessions, current.can_delete_directly)
            if (current.truncated) line(getString(R.string.ps_only_recent))
        }
        if (current.students.isNotEmpty()) {
            line(getString(R.string.ps_students), true)
            current.students.forEach { student ->
                val label = getString(R.string.session_search_student_row, student.name, (student.student_code ?: student.id).toString())
                actionLabel(label) { loadStudent(student) }
            }
        }
    }

    private fun actionLabel(label: String, root: LinearLayout = content, click: () -> Unit) =
        action(R.string.ps_search, root, click).apply { text = label; textAlignment = View.TEXT_ALIGNMENT_VIEW_START }

    private fun loadStudent(student: PastSessionStudent) {
        selectedStudent = student
        frame(0, R.string.main_edit_session_title)
        load({ showError(it) { loadStudent(student) } }, { lookup.studentSessions(student.id) }) { data ->
            action(R.string.ps_clear_student) { selectedStudent = null; renderSearch() }
            line(getString(R.string.ps_sessions_for, student.name), true)
            if (data.sessions.isEmpty()) line(getString(R.string.session_search_no_sessions))
            showSessions(data.sessions, data.can_delete_directly)
        }
    }

    private fun showSessions(rows: List<PastSessionRow>, direct: Boolean) {
        rows.forEach { row ->
            val label = getString(R.string.session_delete_row, (row.session_code ?: row.session_id).toString(), row.date ?: "—")
            val tile = card(label, EnrollmentLabels.classIdentity(this, row.course_title, row.course_code, row.teacher_name))
            if (row.settled) line(getString(R.string.ps_session_locked), root = tile)
            if (row.pending) line(getString(R.string.ps_delete_pending), root = tile)
            val code = row.session_code
            if (row.can_edit && code != null) action(R.string.ps_edit, tile) {
                editor.launch(Intent(this, AttendanceActivity::class.java).apply {
                    putExtra("MODE", "EDIT_SESSION")
                    putExtra("TARGET_SESSION_CODE", code)
                })
            }.contentDescription = getString(R.string.screens_past_edit_code, code)
            if (row.can_delete) action(if (direct) R.string.session_delete_action else R.string.session_delete_request_title, tile) {
                SessionDeletionDialogs(this).confirmSession(row.course_id,
                    SessionDeletionOption(row.session_id, row.session_code, row.date, row.settled, row.pending), direct, null) { refresh() }
            }
        }
    }

    private fun refresh() {
        if (scopedCourseId != null) loadClassSessions() else selectedStudent?.let { loadStudent(it) } ?: search()
    }

    private fun returnToLanding() {
        if (scopedCourseId != null) loadClassSessions() else renderSearch()
    }

    private fun showError(message: String, retry: () -> Unit) {
        content.removeAllViews()
        line(message)
        action(R.string.ps_retry, click = retry)
    }

    private fun wizard(stage: Int, title: String) {
        frame(stage, R.string.missed_start)
        line(getString(R.string.ps_step_title, stage))
        line(title, true)
        if (stage > 1) course?.let { line("${it.title} (${it.code ?: it.id})") }
    }

    private fun hideKeyboard() {
        (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(query.windowToken, 0)
        query.clearFocus()
    }

    private fun startMissed() {
        hideKeyboard()
        stopWork()
        course = null
        roster = null
        members = emptyList()
        status.clear()
        wizard(1, getString(R.string.missed_class))
        load({ showError(it) { startMissed() } }, { missed.classes() }) { courses ->
            val classId = scopedCourseId
            if (classId != null) {
                val selected = courses.firstOrNull { it.id == classId }
                if (selected == null) line(getString(R.string.missed_no_classes))
                else { course = selected; chooseDate() }
            } else {
                if (courses.isEmpty()) line(getString(R.string.missed_no_classes))
                courses.forEach { item -> actionLabel("${item.title} (${item.code ?: item.id})") { course = item; chooseDate() } }
            }
        }
    }

    private fun chooseDate() {
        stopWork()
        wizard(2, getString(R.string.ps_choose_when))
        roster?.let { line(it.date, true) }
        val errorMessage = line("")
        val choose: () -> Unit = {
            errorMessage.text = ""
            showSessionDayPicker(this, roster?.date, defaultToYesterday = true) { date ->
                val active = course ?: return@showSessionDayPicker
                load({ error -> errorMessage.text = error }, { missed.roster(active.id, date) }) {
                    if (roster?.date != it.date) { members = emptyList(); status.clear() }
                    roster = it
                    chooseRoster()
                }
            }
        }
        if (roster == null) footer(R.string.ps_date_select, choose)
        else {
            action(R.string.ps_change_day, click = choose)
            footer(R.string.ps_continue) { chooseRoster() }
        }
    }

    private fun chooseRoster() {
        val available = roster ?: return
        wizard(3, getString(R.string.missed_roster, available.date))
        line(getString(R.string.ps_member_help))
        val choices = available.students.map { student ->
            val hint = when (student.eligibility) {
                "later" -> R.string.missed_later
                "archived" -> R.string.missed_archived
                "unverified" -> R.string.missed_unverified
                else -> null
            }
            CheckBox(this).apply {
                text = listOfNotNull(student.name, student.student_code?.toString(), hint?.let { getString(it) }).joinToString(" · ")
                paint(true)
                minHeight = dp(48)
                isEnabled = student.eligibility == "eligible" || student.eligibility == "unverified"
                isChecked = isEnabled && if (members.isEmpty()) student.eligibility == "eligible" else student in members
                content.addView(this)
            }
        }
        if (choices.none { it.isEnabled }) {
            line(getString(R.string.missed_no_roster))
            return
        }
        val warning = line("")
        footer(R.string.missed_continue) {
            val chosen = available.students.filterIndexed { index, _ -> choices[index].isChecked && choices[index].isEnabled }
            if (chosen.isEmpty()) { warning.setText(R.string.missed_no_roster) }
            else {
                status.keys.retainAll(chosen.map { it.student_id }.toSet())
                members = chosen
                attendanceForm()
            }
        }
    }

    private fun attendanceForm() {
        val available = roster ?: return
        wizard(4, getString(R.string.missed_teacher_attendance, available.date))
        line(getString(R.string.ps_attendance_help))
        val choices = members.map { student ->
            val tile = card(student.name)
            Spinner(this).apply {
                contentDescription = student.name
                minimumHeight = dp(48)
                setPopupBackgroundResource(R.color.ds_bg_surface)
                adapter = ArrayAdapter(this@PastSessionsActivity, android.R.layout.simple_spinner_dropdown_item,
                    statusLabels.map { getString(it) })
                setSelection(status[student.student_id] ?: 0)
                onItemSelectedListener = object : android.widget.AdapterView.OnItemSelectedListener {
                    override fun onItemSelected(parent: android.widget.AdapterView<*>?, view: View?, position: Int, id: Long) {
                        status[student.student_id] = position
                    }
                    override fun onNothingSelected(parent: android.widget.AdapterView<*>?) = Unit
                }
                tile.addView(this, LinearLayout.LayoutParams(-1, -2))
            }
        }
        footer(R.string.ps_preview) {
            members.zip(choices).forEach { (student, control) -> status[student.student_id] = control.selectedItemPosition }
            if (choices.any { it.selectedItemPosition <= 0 }) {
                Snackbar.make(next, R.string.missed_incomplete, Snackbar.LENGTH_LONG).show()
                return@footer
            }
            reviewRequest()
        }
    }

    private fun reviewRequest() {
        val active = course ?: return
        val available = roster ?: return
        wizard(5, getString(R.string.missed_review))
        line(available.date, true)
        line(getString(R.string.ps_approval_help))
        val items = members.map { student ->
            val choice = status.getValue(student.student_id)
            SessionItem(student.student_id, statusCodes[choice], choice == 4)
        }
        members.forEach { student ->
            line(getString(R.string.missed_student_state, student.name, getString(statusLabels[status.getValue(student.student_id)])))
        }
        val absences = items.zip(members).filter { (item, _) -> item.status == "Absent" }
        val teacherShares = if (available.fixed_teacher && absences.isNotEmpty()) {
            line(getString(R.string.teacher_share_absences_title), true)
            absences.map { (item, student) ->
                val control = CheckBox(this).apply {
                    val absence = getString(if (item.excused) R.string.teacher_share_absence_excused else R.string.teacher_share_absence_unexcused)
                    text = getString(R.string.missed_student_state, student.name, absence)
                    paint(true)
                    minHeight = dp(48)
                    content.addView(this)
                }
                student.student_id to control
            }
        } else emptyList()
        footer(R.string.missed_send) {
            val absenceIds = if (available.fixed_teacher) teacherShares.filter { it.second.isChecked }.map { it.first } else null
            val request = MissedRequest(active.id, available.date, items, members.map { it.enrollment_id }, absenceIds)
            submitting = true
            load({ error ->
                submitting = false
                Snackbar.make(next, error, Snackbar.LENGTH_LONG).show()
            }, { missed.send(request) }) {
                submitting = false
                frame(6, R.string.missed_start)
                line(getString(R.string.ps_finish_title), true)
                line(it.message)
                footer(if (scopedCourseId != null) R.string.ps_back_to_class else R.string.ps_back_to_search) { returnToLanding() }
            }
        }
    }

    private fun goBack() {
        if (submitting) {
            Toast.makeText(this, R.string.ps_submitting, Toast.LENGTH_SHORT).show()
            return
        }
        when (step) {
            0 -> if (selectedStudent != null) { stopWork(); selectedStudent = null; renderSearch() } else finish()
            1, 6 -> { stopWork(); returnToLanding() }
            2 -> if (scopedCourseId != null) returnToLanding() else startMissed()
            3 -> chooseDate()
            4 -> chooseRoster()
            5 -> attendanceForm()
        }
    }
}
