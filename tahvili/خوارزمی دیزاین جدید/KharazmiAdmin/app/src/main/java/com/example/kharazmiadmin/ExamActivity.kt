package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.activity.OnBackPressedCallback
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.radiobutton.MaterialRadioButton
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.*

data class ExamListItem(val id: Int, val title: String, val course_title: String, val date: String,
    val duration: Int, val max_score: Float, val status: String)

// API Models for Exam System
data class AttemptStartResponse(
    val attempt_id: Int,
    val duration: Int,
    val questions: List<QuestionItem>
)

data class QuestionItem(
    val id: Int,
    val question_text: String,
    val type: String,
    val options: List<String>
)

data class ReportCardResponse(
    val student_name: String,
    val national_code: String,
    val overall_average: Float,
    val courses: List<ReportCardCourseItem>,
    val comments: String,
    val final_status: String
)

data class ReportCardCourseItem(
    val course_title: String,
    val teacher_name: String,
    val attendance_percentage: Float,
    val grades: List<ReportCardGradeItem>,
    val average_score: Float
)

data class ReportCardGradeItem(
    val title: String,
    val score: Float,
    val max_score: Float
)

data class AnswerItem(
    val question_id: Int,
    val answer_text: String
)

data class AttemptSubmitRequest(
    val answers: List<AnswerItem>
)

data class AttemptSubmitResponse(
    val message: String,
    val is_graded: Boolean,
    val score: Float?
)


/** Retained across a rotation; answers and attempt identifiers are not written into a Bundle. */
class ExamDraft : ViewModel() {
    var attemptId = -1
    var title = ""
    var duration = 0
    var questions = emptyList<QuestionItem>()
    var index = 0
    var submissionUncertain = false
    var frozenPayload: List<AnswerItem>? = null
    val answers = mutableMapOf<Int, String>()
}

class ExamActivity : BaseActivity() {
    private lateinit var flipper: ViewFlipper
    private lateinit var rows: RecyclerView
    private lateinit var report: Button
    private lateinit var next: Button
    private lateinit var previous: Button
    private lateinit var options: RadioGroup
    private lateinit var answer: TextInputEditText
    private lateinit var state: PeopleLoadState
    private lateinit var api: ExamNetworkApi
    private lateinit var draft: ExamDraft
    private var role = "student"
    private var studentId = -1
    private var busy = false
    private var exporting = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_exam_list)
        val prefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        role = prefs.getString("USER_SUB_ROLE", "student") ?: "student"
        studentId = prefs.getInt("USER_ID", -1)
        flipper = findViewById(R.id.examFlipper)
        rows = findViewById(R.id.rvExams)
        report = findViewById(R.id.btnViewReportCard)
        next = findViewById(R.id.btnSubmitExam)
        previous = findViewById(R.id.btnExamPrevious)
        options = findViewById(R.id.rgOptions)
        answer = findViewById(R.id.etAnswerText)
        rows.layoutManager = LinearLayoutManager(this)
        state = PeopleLoadState(this) { loadExams() }
        api = RetrofitClient.getInstance(this).create(ExamNetworkApi::class.java)
        draft = ViewModelProvider(this)[ExamDraft::class.java]
        report.visibility = if (role in listOf("student", "parent")) View.VISIBLE else View.GONE
        report.setOnClickListener { loadAndDisplayReportCard() }
        previous.setOnClickListener {
            if (!busy && draft.index > 0) {
                snapshotAnswer()
                draft.index--
                displayActiveQuestion()
            }
        }
        next.setOnClickListener {
            if (!busy) {
                snapshotAnswer()
                if (draft.index < draft.questions.lastIndex) {
                    draft.index++
                    displayActiveQuestion()
                } else reviewExam()
            }
        }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (busy) return
                if (flipper.displayedChild == 0) { finish(); return }
                redesignAlertDialog(this@ExamActivity)
                    .setTitle(R.string.redesign_exam_exit_title)
                    .setMessage(R.string.redesign_exam_exit_note)
                    .setNegativeButton(R.string.common_cancel, null)
                    .setPositiveButton(R.string.action_back) { _, _ -> finish() }.show()
            }
        })
        if (draft.attemptId > 0 && draft.questions.isNotEmpty()) {
            flipper.displayedChild = 1
            displayActiveQuestion()
            if (draft.submissionUncertain) state.show(R.string.redesign_exam_submit_uncertain, canRetry = false)
        } else loadExams()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        if (flipper.displayedChild == 1 && !busy) snapshotAnswer()
        super.onSaveInstanceState(outState)
    }

    private fun loadExams() {
        if (busy || flipper.displayedChild != 0) return
        if (role !in listOf("student", "parent")) {
            state.show(R.string.redesign_exam_not_available, canRetry = false)
            return
        }
        setBusy(true)
        state.loading()
        rows.adapter = null
        lifecycleScope.launch {
            try {
                val list = api.getExams()
                rows.adapter = ExamRows(list) { item -> if (!busy) showExamEntry(item) }
                if (list.isEmpty()) state.show(R.string.exam_empty, canRetry = false) else state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.failed(R.string.exam_list_error)
            } finally {
                setBusy(false)
            }
        }
    }

    private fun showExamEntry(item: ExamListItem) {
        val detail = listOf(item.course_title, item.date, getString(R.string.redesign_exam_duration, item.duration),
            getString(examStatus(item.status))).filter { it.isNotBlank() }.joinToString("\n")
        val dialog = redesignAlertDialog(this).setTitle(item.title)
        if (role == "student" && item.status == "pending") {
            dialog.setMessage(detail + "\n\n" + getString(R.string.redesign_exam_start_note))
                .setPositiveButton(R.string.exam_start_btn) { _, _ -> startExamAttemptOnServer(item) }
                .setNegativeButton(R.string.common_cancel, null)
        } else dialog.setMessage(detail).setPositiveButton(R.string.btn_dismiss, null)
        dialog.show()
    }

    private fun startExamAttemptOnServer(item: ExamListItem) {
        if (busy || role != "student" || item.status != "pending") return
        setBusy(true)
        state.show(R.string.redesign_exam_starting, canRetry = false)
        lifecycleScope.launch {
            try {
                val result = api.startAttempt(item.id)
                draft.attemptId = result.attempt_id
                draft.title = item.title
                draft.duration = result.duration
                draft.questions = result.questions
                draft.index = 0
                draft.answers.clear()
                draft.submissionUncertain = false
                draft.frozenPayload = null
                if (result.questions.isEmpty() || result.attempt_id <= 0) {
                    rows.adapter = null
                    state.failed(R.string.redesign_exam_question_empty)
                    return@launch
                }
                flipper.displayedChild = 1
                displayActiveQuestion()
                state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                rows.adapter = null
                state.failed(R.string.redesign_exam_start_unknown)
            } finally {
                setBusy(false)
            }
        }
    }

    private fun displayActiveQuestion() {
        val question = draft.questions.getOrNull(draft.index) ?: return
        findViewById<TextView>(R.id.tvActiveExamTitle).text = draft.title
        findViewById<TextView>(R.id.tvExamTimer).text = getString(R.string.redesign_exam_duration, draft.duration)
        findViewById<TextView>(R.id.tvQuestionNumber).text = getString(R.string.exam_q_number, draft.index + 1, draft.questions.size)
        findViewById<TextView>(R.id.tvQuestionText).text = question.question_text
        val objective = question.type in listOf("multiple_choice", "true_false") && question.options.isNotEmpty()
        options.visibility = if (objective) View.VISIBLE else View.GONE
        findViewById<View>(R.id.tilShortAnswer).visibility = if (objective) View.GONE else View.VISIBLE
        options.clearCheck()
        options.removeAllViews()
        val saved = draft.answers[question.id]
        if (objective) {
            question.options.forEach { label ->
                val radio = MaterialRadioButton(this).apply {
                    id = View.generateViewId()
                    text = label
                    minHeight = resources.getDimensionPixelSize(R.dimen.min_touch_target)
                }
                options.addView(radio, RadioGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
                if (label == saved) options.check(radio.id)
            }
        } else answer.setText(saved.orEmpty())
        previous.visibility = if (draft.index > 0) View.VISIBLE else View.GONE
        next.setText(if (draft.index == draft.questions.lastIndex) R.string.redesign_exam_review else R.string.exam_next_btn)
        enableAnswerInput(!busy)
        val scroller = findViewById<ScrollView>(R.id.examQuestionScroll)
        scroller.post { scroller.scrollTo(0, 0) }
    }

    private fun snapshotAnswer() {
        val question = draft.questions.getOrNull(draft.index) ?: return
        draft.answers[question.id] = if (options.visibility == View.VISIBLE)
            options.findViewById<RadioButton>(options.checkedRadioButtonId)?.text?.toString().orEmpty()
            else answer.text?.toString()?.trim().orEmpty()
    }

    private fun reviewExam() {
        val attemptId = draft.attemptId
        if (attemptId <= 0 || draft.questions.isEmpty()) return
        val payload = draft.frozenPayload ?: draft.questions.map { AnswerItem(it.id, draft.answers[it.id].orEmpty()) }
        val answers = payload.count { it.answer_text.isNotBlank() }
        val items = payload.mapIndexed { index, item ->
            getString(R.string.redesign_exam_review_row, index + 1, item.answer_text.ifBlank { getString(R.string.redesign_exam_blank) })
        }
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_exam_review)
            .setMessage(listOf(draft.title, getString(R.string.redesign_exam_review_count, answers, payload.size - answers),
                items.joinToString("\n")).joinToString("\n\n"))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.exam_finish_btn) { _, _ -> submitAllAnswersToServer(attemptId, payload) }
            .show()
    }

    private fun submitAllAnswersToServer(attemptId: Int, payload: List<AnswerItem>) {
        if (busy || role != "student" || attemptId != draft.attemptId || payload.isEmpty()) return
        val title = draft.title
        draft.submissionUncertain = true
        draft.frozenPayload = payload.toList()
        setBusy(true)
        state.show(R.string.exam_submitting, canRetry = false)
        lifecycleScope.launch {
            try {
                val result = api.submitAttempt(attemptId, AttemptSubmitRequest(payload))
                draft.attemptId = -1
                draft.questions = emptyList()
                draft.answers.clear()
                draft.submissionUncertain = false
                draft.frozenPayload = null
                flipper.displayedChild = 0
                rows.adapter = null
                state.ready()
                val score = result.score
                redesignAlertDialog(this@ExamActivity)
                    .setTitle(R.string.exam_done_title)
                    .setMessage(title + "\n\n" + getString(R.string.exam_result_msg, result.message,
                        if (result.is_graded && score != null) getString(R.string.exam_score_is, score) else getString(R.string.exam_descriptive)))
                    .setPositiveButton(R.string.common_understood) { _, _ -> loadExams() }
                    .setCancelable(false).show()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(R.string.redesign_exam_submit_uncertain, canRetry = false)
            } finally {
                setBusy(false)
            }
        }
    }

    private fun loadAndDisplayReportCard() {
        if (busy || exporting || flipper.displayedChild != 0) return
        val targetId = if (role == "parent") intent.getIntExtra("STUDENT_ID", -1) else studentId
        if (targetId <= 0) {
            state.show(R.string.exam_sid_bad, canRetry = false)
            return
        }
        setBusy(true)
        state.show(R.string.exam_report_loading, canRetry = false)
        lifecycleScope.launch {
            try {
                val card = api.getReportCard(targetId)
                state.ready()
                showReportCard(card, targetId)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(R.string.exam_report_error, canRetry = false)
            } finally {
                setBusy(false)
            }
        }
    }

    private fun showReportCard(card: ReportCardResponse, studentId: Int) {
        val missing = getString(R.string.ds_value_placeholder)
        val identity = listOf(getString(R.string.portal_person_name, card.student_name.ifBlank { missing }),
            getString(R.string.exam_card_row, card.national_code.ifBlank { missing }, card.overall_average)).joinToString("\n")
        val text = buildString {
            if (card.courses.isEmpty()) appendLine(getString(R.string.redesign_exam_report_empty))
            card.courses.forEach { course ->
                if (isNotEmpty()) appendLine()
                appendLine(getString(R.string.exam_rep_course, course.course_title.ifBlank { missing }, course.teacher_name.ifBlank { missing }))
                append(getString(R.string.exam_rep_avg, course.average_score, course.attendance_percentage))
                course.grades.forEach { appendLine(getString(R.string.redesign_grade_values, it.title, it.score, it.max_score)) }
            }
            if (isNotEmpty()) appendLine()
            if (card.comments.isNotBlank()) appendLine(getString(R.string.exam_rep_feedback, card.comments))
            append(getString(R.string.exam_rep_final, card.final_status.ifBlank { missing }))
        }
        val builder = redesignAlertDialog(this)
        val view = LayoutInflater.from(builder.context).inflate(R.layout.dialog_exam_report, null)
        view.findViewById<TextView>(R.id.tvExamReportIdentity).text = identity
        view.findViewById<TextView>(R.id.tvExamReportContent).text = text
        builder.setTitle(R.string.redesign_exam_report_title)
            .setView(view)
            .setPositiveButton(R.string.btn_dismiss, null)
            .setNeutralButton(R.string.redesign_exam_pdf) { _, _ -> downloadReportCardPdf(studentId) }
            .show()
    }

    private fun downloadReportCardPdf(studentId: Int) {
        if (exporting || busy) return
        val base = RetrofitClient.getInstance(this).baseUrl().toString()
        ReportExporter.exportToExcel(this, "${base}students/$studentId/report_card/pdf",
            "report-card-$studentId.pdf", mimeType = "application/pdf",
            onStart = { exporting = true; setBusy(false); state.show(R.string.exam_pdf_downloading, canRetry = false) },
            onComplete = { exporting = false; setBusy(false); state.ready() },
            onError = { exporting = false; setBusy(false); state.show(R.string.redesign_exam_pdf_error, canRetry = false) })
    }

    private fun setBusy(value: Boolean) {
        busy = value
        next.isEnabled = !value
        previous.isEnabled = !value
        report.isEnabled = !value && !exporting
        enableAnswerInput(!value)
    }

    private fun enableAnswerInput(enabled: Boolean) {
        val editable = enabled && draft.frozenPayload == null
        answer.isEnabled = editable
        (0 until options.childCount).forEach { options.getChildAt(it).isEnabled = editable }
    }
}

private fun examStatus(status: String): Int = when (status) {
    "pending" -> R.string.redesign_exam_pending
    "attempted" -> R.string.redesign_exam_attempted
    else -> R.string.redesign_hw_status_unknown
}

private class ExamRows(private val items: List<ExamListItem>, private val onClick: (ExamListItem) -> Unit) :
    RecyclerView.Adapter<ExamRows.Holder>() {
    class Holder(view: View) : RecyclerView.ViewHolder(view) {
        val title: TextView = view.findViewById(R.id.tvExamEntryTitle)
        val scope: TextView = view.findViewById(R.id.tvExamEntryContext)
        val status: TextView = view.findViewById(R.id.tvExamEntryStatus)
    }
    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): Holder = Holder(
        LayoutInflater.from(parent.context).inflate(R.layout.item_exam_entry, parent, false))
    override fun getItemCount(): Int = items.size
    override fun onBindViewHolder(holder: Holder, position: Int) {
        val item = items[position]
        val context = holder.itemView.context
        val missing = context.getString(R.string.ds_value_placeholder)
        holder.title.text = item.title.ifBlank { missing }
        holder.scope.text = listOf(context.getString(R.string.rebuild_learning_course, item.course_title.ifBlank { missing }),
            context.getString(R.string.redesign_portal_date, item.date.ifBlank { missing })).joinToString("\n")
        holder.status.setText(examStatus(item.status))
        holder.itemView.setOnClickListener { onClick(item) }
    }
}
