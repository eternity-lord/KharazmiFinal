package com.example.kharazmiadmin

import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class SubmitGradeActivity : BaseActivity() {
    private lateinit var state: PeopleLoadState
    private var saving = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_submit_grade)
        state = PeopleLoadState(this) {}
        val studentId = intent.getIntExtra("STUDENT_ID", -1)
        val courseId = intent.getIntExtra("COURSE_ID", -1)
        val header = findViewById<TextView>(R.id.tvSubmitGradeHeader)
        val submit = findViewById<Button>(R.id.btnSubmitGradeFinal)
        val selectClass = findViewById<Button>(R.id.btnGradeChooseContext)
        if (studentId <= 0 || courseId <= 0) {
            header.setText(R.string.redesign_grade_choose_help)
            findViewById<View>(R.id.gradeFormCard).visibility = View.GONE
            submit.visibility = View.GONE
            selectClass.visibility = View.VISIBLE
            selectClass.setOnClickListener {
                startActivity(Intent(this, ClassManagementActivity::class.java))
                finish()
            }
            return
        }
        val student = intent.getStringExtra("STUDENT_NAME")?.takeIf { it.isNotBlank() } ?: studentId.toString()
        val course = intent.getStringExtra("COURSE_NAME")?.takeIf { it.isNotBlank() } ?: courseId.toString()
        val contextLabel = getString(R.string.redesign_grade_context, student, course)
        header.text = contextLabel
        val title = findViewById<TextInputEditText>(R.id.etExamTitle)
        val score = findViewById<TextInputEditText>(R.id.etScore)
        val maximum = findViewById<TextInputEditText>(R.id.etMaxScore)
        val description = findViewById<TextInputEditText>(R.id.etDesc)
        val fields = listOf(title, score, maximum, description)
        val titleInput = findViewById<TextInputLayout>(R.id.gradeTitleInput)
        val scoreInput = findViewById<TextInputLayout>(R.id.gradeScoreInput)
        val maximumInput = findViewById<TextInputLayout>(R.id.gradeMaximumInput)
        title.doAfterTextChanged { titleInput.error = null }
        score.doAfterTextChanged { scoreInput.error = null }
        maximum.doAfterTextChanged {
            maximumInput.error = null
            scoreInput.error = null
        }
        submit.setOnClickListener {
            if (saving) return@setOnClickListener
            val examTitle = title.text.toString().trim()
            if (examTitle.isEmpty()) {
                titleInput.error = getString(R.string.redesign_grade_title_error)
                title.requestFocus()
                return@setOnClickListener
            }
            val max = InputValidation.normalizeDigits(maximum.text.toString()).replace('٫', '.').toFloatOrNull()
            if (max == null || !max.isFinite() || max <= 0f) {
                maximumInput.error = getString(R.string.redesign_grade_max_error)
                maximum.requestFocus()
                return@setOnClickListener
            }
            val value = InputValidation.normalizeDigits(score.text.toString()).replace('٫', '.').toFloatOrNull()
            if (value == null || !InputValidation.isValidScore(value, max)) {
                scoreInput.error = getString(R.string.sgrade_score_error)
                score.requestFocus()
                return@setOnClickListener
            }
            val data = GradeSubmitData(student_id = studentId, course_id = courseId, exam_title = examTitle,
                score = value, max_score = max, date = SimpleDateFormat("yyyy/MM/dd", Locale.US).format(Date()),
                description = description.text.toString().trim())
            val summary = listOfNotNull(contextLabel, getString(R.string.redesign_grade_values, examTitle, value, max),
                data.description.takeIf { it.isNotBlank() }?.let { getString(R.string.rebuild_learning_description, it) })
            redesignAlertDialog(this)
                .setTitle(R.string.redesign_grade_review)
                .setMessage(summary.joinToString("\n\n"))
                .setNegativeButton(R.string.common_cancel, null)
                .setPositiveButton(R.string.redesign_grade_confirm) { _, _ -> sendGrade(data, submit, fields) }
                .show()
        }
    }

    private fun sendGrade(data: GradeSubmitData, submit: Button, fields: List<TextInputEditText>) {
        if (saving) return
        saving = true
        submit.isEnabled = false
        fields.forEach { it.isEnabled = false }
        state.show(R.string.redesign_grade_saving, canRetry = false)
        lifecycleScope.launch {
            try {
                val api = RetrofitClient.getInstance(this@SubmitGradeActivity).create(GradeApi::class.java)
                val res = api.submitGrade(data)
                CacheManager.clear(this@SubmitGradeActivity, "student_grades_${data.student_id}")
                Toast.makeText(this@SubmitGradeActivity, res.message, Toast.LENGTH_LONG).show()
                finish()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                val code = (error as? HttpException)?.code()
                state.show(when (code) {
                    401, 403 -> R.string.redesign_grade_forbidden
                    400, 404, 422 -> R.string.sgrade_error
                    else -> R.string.redesign_grade_unknown
                }, canRetry = false)
                if (code in listOf(400, 404, 422)) submit.isEnabled = true
            } finally {
                saving = false
                fields.forEach { it.isEnabled = true }
            }
        }
    }
}
