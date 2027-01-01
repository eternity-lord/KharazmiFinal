package com.example.kharazmiadmin

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.appbar.MaterialToolbar
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

class TeacherWeeklySlotActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(TeacherWeeklyScheduleApi::class.java) }

    private val picker = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            setResult(Activity.RESULT_OK, result.data)
            finish()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val id = intent.getIntExtra(COURSE_ID, 0)
        val day = intent.getIntExtra(DAY, -1)
        val start = intent.getIntExtra(START, -1)
        val end = intent.getIntExtra(END, -1)
        if (id <= 0 || day !in 0..6) { finish(); return }
        setContentView(R.layout.activity_teacher_weekly_slot)
        findViewById<MaterialToolbar>(R.id.weeklySlotBack).setNavigationOnClickListener { finish() }
        findViewById<TextView>(R.id.weeklySlotClassName).text = intent.getStringExtra(NAME)
        findViewById<TextView>(R.id.weeklySlotClassCode).text = intent.getStringExtra(CODE)
            ?.takeIf { it.isNotBlank() } ?: getString(R.string.weekly_no_code)
        val rosterState = findViewById<TextView>(R.id.weeklySlotRosterState)
        val students = findViewById<LinearLayout>(R.id.weeklySlotRoster)
        lifecycleScope.launch {
            try {
                val rows = api.roster(id).students
                rosterState.isVisible = rows.isEmpty()
                rosterState.setText(R.string.weekly_students_empty)
                rows.forEach { row ->
                    students.addView(TextView(this@TeacherWeeklySlotActivity).apply {
                        text = row.name
                        setTextAppearance(R.style.TextAppearance_Kharazmi_DS_Body)
                        val vertical = resources.getDimensionPixelSize(R.dimen.spacing_xs)
                        setPadding(0, vertical, 0, vertical)
                    })
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                rosterState.setText(R.string.weekly_roster_error)
            }
        }
        val change = findViewById<View>(R.id.weeklySlotChange)
        change.isVisible = WeeklySlots.isAssignable(start, end)
        change.setOnClickListener {
            picker.launch(TeacherWeeklyPickerActivity.open(this, day, start, id,
                intent.getStringExtra(NAME), intent.getStringExtra(CODE)))
        }
    }

    companion object {
        private const val COURSE_ID = "course_id"
        private const val DAY = "day"
        private const val START = "start"
        private const val END = "end"
        private const val NAME = "name"
        private const val CODE = "code"

        internal fun open(context: Context, day: Int, course: WeeklyCourse) =
            Intent(context, TeacherWeeklySlotActivity::class.java).apply {
                putExtra(COURSE_ID, course.id)
                putExtra(DAY, day)
                putExtra(START, course.start_minute ?: -1)
                putExtra(END, course.end_minute ?: -1)
                putExtra(NAME, course.name)
                putExtra(CODE, course.code)
            }
    }
}

internal fun weeklySlotError(context: Context, failure: Exception): String =
    (failure as? HttpException)?.let { http ->
        runCatching { JSONObject(http.response()?.errorBody()?.string().orEmpty()).opt("detail") as? String }.getOrNull()
    } ?: context.getString(R.string.weekly_save_error)
