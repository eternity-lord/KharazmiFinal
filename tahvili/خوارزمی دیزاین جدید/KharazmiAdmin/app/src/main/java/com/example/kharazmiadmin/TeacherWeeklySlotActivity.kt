package com.example.kharazmiadmin

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.appbar.MaterialToolbar
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

class TeacherWeeklySlotActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(TeacherWeeklyScheduleApi::class.java) }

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
        val changeState = findViewById<TextView>(R.id.weeklySlotChangeState)
        change.isVisible = WeeklySlots.isAssignable(start, end)
        change.setOnClickListener {
            change.isEnabled = false
            changeState.isVisible = false
            lifecycleScope.launch {
                try {
                    val courses = api.classes().classes
                    change.isEnabled = true
                    chooseWeeklyClass(this@TeacherWeeklySlotActivity, courses, start, id) { selected ->
                        change.isEnabled = false
                        changeState.isVisible = true
                        changeState.setText(R.string.weekly_saving)
                        lifecycleScope.launch {
                            try {
                                api.saveSlot(day, WeeklySlotSelection(selected.id, start, id))
                                setResult(Activity.RESULT_OK)
                                finish()
                            } catch (cancelled: CancellationException) {
                                throw cancelled
                            } catch (failure: Exception) {
                                changeState.text = weeklySlotError(this@TeacherWeeklySlotActivity, failure)
                                change.isEnabled = true
                            }
                        }
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (_: Exception) {
                    changeState.setText(R.string.weekly_load_failed)
                    changeState.isVisible = true
                    change.isEnabled = true
                }
            }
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

internal fun chooseWeeklyClass(
    context: Context, courses: List<WeeklyCourse>, start: Int, previousId: Int?, select: (WeeklyCourse) -> Unit
) {
    val choices = courses.filter {
        it.id != previousId && (it.days.isEmpty() || (it.start_minute == start && it.end_minute == start + WeeklySlots.LENGTH))
    }
    val builder = redesignAlertDialog(context).setTitle(R.string.weekly_pick_class)
        .setNegativeButton(R.string.weekly_cancel, null)
    if (choices.isEmpty()) {
        builder.setMessage(R.string.weekly_no_slot_classes).show()
    } else {
        val duplicates = choices.groupingBy { it.name }.eachCount()
        val labels = choices.map {
            if (duplicates.getValue(it.name) > 1 && it.code.isNotBlank()) context.getString(R.string.weekly_with_code, it.name, it.code)
            else it.name
        }.toTypedArray()
        builder.setItems(labels) { _, index -> select(choices[index]) }.show()
    }
}

internal fun weeklySlotError(context: Context, failure: Exception): String =
    (failure as? HttpException)?.let { http ->
        runCatching { JSONObject(http.response()?.errorBody()?.string().orEmpty()).opt("detail") as? String }.getOrNull()
    } ?: context.getString(R.string.weekly_save_error)
