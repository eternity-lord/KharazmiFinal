package com.example.kharazmiadmin

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.appbar.MaterialToolbar
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

class TeacherWeeklySlotActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(TeacherWeeklyScheduleApi::class.java) }

    private var removing = false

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
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() { if (!removing) finish() }
        })
        findViewById<MaterialToolbar>(R.id.weeklySlotBack).setNavigationOnClickListener {
            onBackPressedDispatcher.onBackPressed()
        }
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
        val remove = findViewById<View>(R.id.weeklySlotRemove)
        remove.isVisible = start in 0 until end && end <= 1440
        remove.setOnClickListener {
            val className = findViewById<TextView>(R.id.weeklySlotClassName).text
            val dayName = resources.getStringArray(R.array.weekly_days)[day]
            val time = getString(R.string.weekly_interval, WeeklySlots.clock(start), WeeklySlots.clock(end))
            MaterialAlertDialogBuilder(this)
                .setTitle(R.string.weekly_slot_remove)
                .setMessage(getString(R.string.weekly_slot_remove_confirm, className, dayName, time))
                .setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(android.R.string.ok) { _, _ ->
                    removing = true
                    change.isEnabled = false
                    remove.isEnabled = false
                    lifecycleScope.launch {
                        try {
                            api.removeSlot(day, id, start, end)
                            Toast.makeText(this@TeacherWeeklySlotActivity, R.string.weekly_slot_removed, Toast.LENGTH_SHORT).show()
                            setResult(Activity.RESULT_OK)
                            finish()
                        } catch (cancelled: CancellationException) {
                            throw cancelled
                        } catch (failure: Exception) {
                            MaterialAlertDialogBuilder(this@TeacherWeeklySlotActivity)
                                .setTitle(R.string.weekly_slot_remove_failed)
                                .setMessage(weeklySlotError(this@TeacherWeeklySlotActivity, failure, R.string.weekly_slot_remove_failed))
                                .setPositiveButton(android.R.string.ok, null)
                                .show()
                        } finally {
                            removing = false
                            change.isEnabled = true
                            remove.isEnabled = true
                        }
                    }
                }.show()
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

internal fun weeklySlotError(context: Context, failure: Exception, fallback: Int = R.string.weekly_save_error): String =
    (failure as? HttpException)?.let { http ->
        runCatching { JSONObject(http.response()?.errorBody()?.string().orEmpty()).opt("detail") as? String }.getOrNull()
    } ?: context.getString(fallback)
