package com.example.kharazmiadmin

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import java.io.ByteArrayOutputStream
import java.util.UUID
import java.text.DecimalFormat

// API Models for Homework
data class HomeworkCreateRequest(
    val course_id: Int,
    val title: String,
    val description: String,
    val due_date: String,
    val max_score: Float = 20.0f
)

data class HomeworkResponseModel(
    val id: Int,
    val course_id: Int,
    val course_title: String,
    val title: String,
    val description: String,
    val due_date: String,
    val max_score: Float,
    val status: String,
    val created_at: String
)

data class HomeworkItem(
    val id: Int,
    val course_title: String,
    val title: String,
    val description: String,
    val due_date: String,
    val max_score: Float,
    val status: String,
    val score: Float?,
    val feedback: String?
)

data class HomeworkSubmissionItem(
    val id: Int,
    val homework_id: Int,
    val student_id: Int,
    val student_name: String,
    val file_path: String?,
    val status: String,
    val score: Float?,
    val feedback: String?
)

data class GradeSubmissionRequest(
    val score: Float,
    val feedback: String
)


class HomeworkActivity : BaseActivity() {
    private lateinit var flipper: ViewFlipper
    private lateinit var rvHomeworks: RecyclerView
    private lateinit var etTitle: TextInputEditText
    private lateinit var etDesc: TextInputEditText
    private lateinit var etDue: TextInputEditText
    private lateinit var submit: Button
    private lateinit var upload: Button
    private lateinit var back: Button
    private lateinit var api: HomeworkNetworkApi
    private lateinit var state: PeopleLoadState
    private var role = "student"
    private var courseId = -1
    private var parentStudentId = -1
    private var activeHomework: HomeworkItem? = null
    private var reading = false
    private var writing = false
    private val createdHere = mutableListOf<HomeworkItem>()
    private val chooseFile = registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        val homework = activeHomework
        if (uri != null && role == "student" && homework != null && !writing && flipper.displayedChild == 1) {
            reviewFile(homework, uri)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_homework_list)
        role = getSharedPreferences("UserCreds", Context.MODE_PRIVATE).getString("USER_SUB_ROLE", null) ?: "student"
        courseId = intent.getIntExtra("COURSE_ID", -1)
        parentStudentId = intent.getIntExtra("STUDENT_ID", -1)
        flipper = findViewById(R.id.homeworkFlipper)
        rvHomeworks = findViewById(R.id.rvHomeworks)
        rvHomeworks.layoutManager = LinearLayoutManager(this)
        etTitle = findViewById(R.id.etHwTitle)
        etDesc = findViewById(R.id.etHwDesc)
        etDue = findViewById(R.id.etHwDueDate)
        submit = findViewById(R.id.btnSubmitHomework)
        upload = findViewById(R.id.btnUploadFile)
        back = findViewById(R.id.btnBackToList)
        val canCreate = role == "teacher" && courseId > 0
        findViewById<View>(R.id.homeworkCreateScroll).visibility = if (canCreate) View.VISIBLE else View.GONE
        if (canCreate) findViewById<TextView>(R.id.tvHomeworkCreateScope).text = createScope()
        state = PeopleLoadState(this) { loadHomeworks() }
        api = RetrofitClient.getInstance(this).create(HomeworkNetworkApi::class.java)
        submit.setOnClickListener { createHomework() }
        back.setOnClickListener {
            if (!writing) {
                activeHomework = null
                flipper.displayedChild = 0
                loadHomeworks()
            }
        }
        upload.setOnClickListener {
            if (!writing && role == "student" && activeHomework?.status != "graded") chooseFile.launch("*/*")
        }
        loadHomeworks()
    }

    private fun loadHomeworks() {
        if (reading || writing) return
        if (role == "teacher") {
            bindRows(createdHere)
            state.show(if (courseId > 0) R.string.redesign_hw_teacher_scope else R.string.hw_class_bad, canRetry = false)
            return
        }
        if (role !in listOf("student", "parent") || (role == "parent" && parentStudentId <= 0)) {
            state.show(R.string.redesign_hw_context_missing, canRetry = false)
            return
        }
        reading = true
        rvHomeworks.adapter = null
        state.loading()
        lifecycleScope.launch {
            try {
                val rows = if (role == "parent") api.getParentChildHomeworks(parentStudentId) else api.getStudentHomeworks()
                bindRows(rows)
                if (rows.isEmpty()) state.show(R.string.redesign_hw_empty, canRetry = false) else state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.failed(R.string.hw_load_error)
            } finally {
                reading = false
            }
        }
    }

    private fun bindRows(rows: List<HomeworkItem>) {
        rvHomeworks.adapter = HomeworkAdapter(rows.toList()) { item -> if (!writing) showHomeworkDetails(item) }
    }

    private fun createScope(): String = intent.getStringExtra("COURSE_NAME")?.takeIf { it.isNotBlank() }
        ?.let { getString(R.string.rebuild_learning_course, it) }
        ?: getString(R.string.rebuild_homework_course_id, courseId)

    private fun createHomework() {
        if (role != "teacher" || courseId <= 0 || writing) return
        val title = etTitle.text.toString().trim()
        val due = etDue.text.toString().trim()
        if (title.isEmpty()) { etTitle.error = getString(R.string.redesign_hw_title_required); return }
        if (JalaliUtils.parseProjectDate(due) == null) { etDue.error = getString(R.string.redesign_hw_date_invalid); return }
        val request = HomeworkCreateRequest(courseId, title, etDesc.text.toString().trim(), due)
        val summary = listOfNotNull(createScope(), getString(R.string.rebuild_homework_target, request.title, request.due_date),
            request.description.takeIf { it.isNotBlank() }?.let { getString(R.string.rebuild_learning_description, it) })
        redesignAlertDialog(this)
            .setTitle(R.string.rebuild_homework_review_title)
            .setMessage(summary.joinToString("\n\n"))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.rebuild_homework_confirm) { _, _ -> publishHomework(request) }
            .show()
    }

    private fun publishHomework(request: HomeworkCreateRequest) {
        if (role != "teacher" || courseId <= 0 || request.course_id != courseId || writing) return
        setWriting(true, R.string.redesign_hw_creating)
        lifecycleScope.launch {
            try {
                val result = api.createHomework(request)
                val row = HomeworkItem(result.id, result.course_title, result.title, result.description, result.due_date,
                    result.max_score, result.status, null, null)
                createdHere.add(0, row)
                bindRows(createdHere)
                etTitle.text?.clear()
                etDesc.text?.clear()
                etDue.text?.clear()
                state.show(R.string.hw_created, canRetry = false)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(R.string.redesign_hw_create_unknown, canRetry = false)
            } finally {
                setWriting(false)
            }
        }
    }

    private fun showHomeworkDetails(hw: HomeworkItem) {
        activeHomework = hw
        state.ready()
        findViewById<TextView>(R.id.tvHwDetailTitle).text = hw.title
        val missing = getString(R.string.ds_value_placeholder)
        findViewById<TextView>(R.id.tvHwDetailCourse).text = getString(R.string.rebuild_learning_course, hw.course_title.ifBlank { missing })
        findViewById<TextView>(R.id.tvHwDetailDesc).apply {
            text = hw.description
            visibility = if (hw.description.isBlank()) View.GONE else View.VISIBLE
        }
        findViewById<TextView>(R.id.tvHwDetailDueDate).text = getString(R.string.hw_due_row, hw.due_date.ifBlank { missing })
        findViewById<TextView>(R.id.tvHomeworkDetailStatus).text = listOfNotNull(
            getString(homeworkStatus(hw.status)), hw.score?.let { getString(R.string.redesign_hw_score, it, hw.max_score) },
            hw.feedback?.takeIf { it.isNotBlank() }
        ).joinToString("\n")
        findViewById<View>(R.id.llStudentSubmitSection).visibility =
            if (role == "student" && hw.status != "graded") View.VISIBLE else View.GONE
        findViewById<View>(R.id.llTeacherSubmissionsSection).visibility = if (role == "teacher") View.VISIBLE else View.GONE
        flipper.displayedChild = 1
    }

    private fun reviewFile(hw: HomeworkItem, uri: Uri) {
        setWriting(true, R.string.redesign_hw_file_reviewing)
        lifecycleScope.launch {
            try {
                val fileName = withContext(Dispatchers.IO) {
                    contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
                        if (it.moveToFirst()) it.getString(0) else null
                    }
                }?.substringAfterLast('/') ?: ""
                val extension = fileName.substringAfterLast('.', "").lowercase()
                if (extension !in setOf("pdf", "docx", "png", "jpg", "jpeg", "xlsx")) {
                    state.show(R.string.redesign_hw_file_type, canRetry = false)
                    return@launch
                }
                state.ready()
                redesignAlertDialog(this@HomeworkActivity)
                    .setTitle(R.string.redesign_hw_review_title)
                    .setMessage(getString(R.string.redesign_hw_review_body, hw.title, hw.course_title, fileName))
                    .setNegativeButton(R.string.common_cancel, null)
                    .setPositiveButton(R.string.redesign_hw_send) { _, _ -> sendFile(hw, uri, extension) }
                    .show()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(R.string.redesign_hw_file_unreadable, canRetry = false)
            } finally {
                setWriting(false)
            }
        }
    }

    private fun sendFile(hw: HomeworkItem, uri: Uri, extension: String) {
        if (writing || role != "student" || activeHomework?.id != hw.id || hw.status == "graded") return
        setWriting(true, R.string.hw_file_loading)
        lifecycleScope.launch {
            try {
                val bytes = withContext(Dispatchers.IO) {
                    val max = 10 * 1024 * 1024
                    contentResolver.openInputStream(uri)?.use { input ->
                        val output = ByteArrayOutputStream()
                        val buffer = ByteArray(8192)
                        while (true) {
                            ensureActive()
                            val read = input.read(buffer)
                            if (read < 0) break
                            if (output.size() + read > max) return@withContext null
                            output.write(buffer, 0, read)
                        }
                        output.toByteArray().takeIf { it.isNotEmpty() }
                    }
                }
                if (bytes == null) {
                    state.show(R.string.redesign_hw_file_size, canRetry = false)
                    return@launch
                }
                val part = MultipartBody.Part.createFormData("file", "homework.${UUID.randomUUID()}.$extension",
                    RequestBody.create(MediaType.parse("application/octet-stream"), bytes))
                val result = api.submitHomework(hw.id, part)
                Toast.makeText(this@HomeworkActivity, result.message, Toast.LENGTH_SHORT).show()
                activeHomework = null
                flipper.displayedChild = 0
                setWriting(false)
                loadHomeworks()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                state.show(R.string.redesign_hw_upload_unknown, canRetry = false)
            } finally {
                setWriting(false)
            }
        }
    }

    private fun setWriting(active: Boolean, label: Int = 0) {
        writing = active
        listOf(submit, upload, back).forEach { it.isEnabled = !active }
        listOf(etTitle, etDesc, etDue).forEach { it.isEnabled = !active }
        if (active) state.show(label, canRetry = false)
    }

    private fun homeworkStatus(status: String): Int = when (status) {
        "submitted" -> R.string.hw_st_submitted
        "late" -> R.string.hw_st_late
        "graded" -> R.string.hw_st_graded
        "pending" -> R.string.hw_st_pending
        else -> R.string.redesign_hw_status_unknown
    }
}

class HomeworkAdapter(
    private val list: List<HomeworkItem>,
    private val onClick: (HomeworkItem) -> Unit
) : RecyclerView.Adapter<HomeworkAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(R.id.tvHwTitle)
        val course: TextView = v.findViewById(R.id.tvHwCourseTitle)
        val date: TextView = v.findViewById(R.id.tvHwDueDate)
        val score: TextView = v.findViewById(R.id.tvHwScore)
        val feedback: TextView = v.findViewById(R.id.tvHwFeedback)
        val status: TextView = v.findViewById(R.id.tvHwStatus)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_homework, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.title.text = item.title
        holder.course.text = item.course_title
        val context = holder.itemView.context
        holder.date.text = context.getString(R.string.hw_due_short, item.due_date.ifBlank { context.getString(R.string.ds_value_placeholder) })

        val statusVal = item.status.lowercase()
        holder.status.text = when (statusVal) {
            "pending" -> holder.itemView.context.getString(R.string.hw_st_pending)
            "submitted" -> holder.itemView.context.getString(R.string.hw_st_submitted)
            "graded" -> holder.itemView.context.getString(R.string.hw_st_graded)
            "late" -> holder.itemView.context.getString(R.string.hw_st_late)
            else -> context.getString(R.string.redesign_hw_status_unknown)
        }

        if (item.score != null) {
            holder.score.text = holder.itemView.context.getString(R.string.hw_score_row, item.score, item.max_score)
            holder.score.visibility = View.VISIBLE
        } else {
            holder.score.visibility = View.GONE
        }

        if (!item.feedback.isNullOrEmpty()) {
            holder.feedback.text = holder.itemView.context.getString(R.string.hw_feedback_row, item.feedback)
            holder.feedback.visibility = View.VISIBLE
        } else {
            holder.feedback.visibility = View.GONE
        }

        holder.itemView.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}

class SubmissionsAdapter(
    private val list: List<HomeworkSubmissionItem>,
    private val onGradeClick: (HomeworkSubmissionItem) -> Unit
) : RecyclerView.Adapter<SubmissionsAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val name: TextView = v.findViewById(R.id.tvStudentName)
        val details: TextView = v.findViewById(R.id.tvSubmissionDetails)
        val btnGrade: MaterialButton = v.findViewById(R.id.btnGradeSubmission)
        val status: TextView = v.findViewById(R.id.tvSubmissionStatus)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(R.layout.item_submission, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.name.text = item.student_name
        
        val statusVal = item.status.lowercase()
        holder.status.text = when (statusVal) {
            "submitted" -> holder.itemView.context.getString(R.string.hw_st_submitted)
            "graded" -> holder.itemView.context.getString(R.string.hw_st_graded)
            "late" -> holder.itemView.context.getString(R.string.hw_st_late2)
            else -> item.status
        }

        if (item.score != null) {
            holder.details.text = holder.itemView.context.getString(R.string.hw_det_row, item.score, item.feedback ?: "---")
        } else {
            holder.details.text = holder.itemView.context.getString(R.string.hw_det_wait)
        }

        holder.btnGrade.setOnClickListener { onGradeClick(item) }
    }

    override fun getItemCount() = list.size
}
