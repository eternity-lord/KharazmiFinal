package com.example.kharazmiadmin

import android.app.Activity
import android.os.Bundle
import android.view.View
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.doOnNextLayout
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

private const val SCROLL_X = "weekly_scroll_x"
private const val SCROLL_Y = "weekly_scroll_y"

class TeacherWeeklyScheduleActivity : BaseActivity() {
    private val api by lazy { RetrofitClient.getInstance(this).create(TeacherWeeklyScheduleApi::class.java) }
    private val table by lazy { TeacherWeeklyGrid(this) }
    private val days by lazy { resources.getStringArray(R.array.weekly_days) }
    private lateinit var status: TextView
    private lateinit var retry: View
    private lateinit var grid: LinearLayout
    private var courses = emptyList<WeeklyCourse>()
    private var firstRender = true
    private var refreshing = false
    private var returnScroll: Pair<Int, Int>? = null
    private var highlighted: Triple<Int, Int, Int>? = null
    private val slotResult = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val day = result.data?.getIntExtra(TeacherWeeklyPickerActivity.DAY, -1) ?: -1
            val course = result.data?.getIntExtra(TeacherWeeklyPickerActivity.COURSE, -1) ?: -1
            val start = result.data?.getIntExtra(TeacherWeeklyPickerActivity.START, -1) ?: -1
            if (day in 0..6 && course > 0 && start >= 0) highlighted = Triple(day, course, start)
            returnScroll = returnScroll ?: currentScroll()
            refresh()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_teacher_weekly_schedule)
        if (savedInstanceState?.containsKey(SCROLL_X) == true) {
            returnScroll = savedInstanceState.getInt(SCROLL_X) to savedInstanceState.getInt(SCROLL_Y)
        }
        status = findViewById(R.id.weeklyStatus)
        retry = findViewById(R.id.weeklyRetry)
        grid = findViewById(R.id.weeklyGrid)
        findViewById<View>(R.id.weeklyBack).setOnClickListener { finish() }
        retry.setOnClickListener { refresh() }
        refresh()
    }

    private fun refresh() {
        if (refreshing) return
        refreshing = true
        retry.isVisible = false
        status.isVisible = true
        status.setText(R.string.weekly_loading)
        lifecycleScope.launch {
            try {
                courses = api.classes().classes
                render()
                when {
                    courses.isEmpty() -> status.setText(R.string.weekly_no_courses)
                    courses.none { it.occurrences().any { slot -> slot.days.isNotEmpty() && slot.start_minute != null && slot.end_minute != null } } ->
                        status.setText(R.string.weekly_empty)
                    else -> status.isVisible = false
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                status.setText(R.string.weekly_load_failed)
                retry.isVisible = true
            } finally {
                refreshing = false
            }
        }
    }

    private fun render() {
        val outside = table.render(grid, findViewById(R.id.weeklyDayLabels), courses, ::showDetails, ::assignEmptySlot, highlighted)
        highlighted = null
        val other = findViewById<LinearLayout>(R.id.weeklyOutside)
        other.removeAllViews()
        other.isVisible = outside.isNotEmpty()
        if (outside.isNotEmpty()) other.addView(label(getString(R.string.weekly_outside)))
        outside.forEach { course ->
            other.addView(label("${courseLabel(course)}\n${course.days.mapNotNull { days.getOrNull(it) }.joinToString("، ")} • " +
                table.interval(course.start_minute!!, course.end_minute!!)).apply {
                minHeight = resources.getDimensionPixelSize(R.dimen.min_touch_target)
                isFocusable = true
                setOnClickListener { showDetails(course.days.first(), course) }
            })
        }
        val previousScroll = returnScroll
        if (firstRender || previousScroll != null) {
            firstRender = false
            returnScroll = null
            val horizontal = findViewById<HorizontalScrollView>(R.id.weeklyHorizontal)
            val vertical = findViewById<ScrollView>(R.id.weeklyVertical)
            grid.doOnNextLayout {
                horizontal.post {
                    horizontal.scrollTo(previousScroll?.first ?: (grid.width - horizontal.width).coerceAtLeast(0), 0)
                    if (previousScroll != null) vertical.scrollTo(0, previousScroll.second)
                }
            }
        }
    }

    private fun currentScroll() = findViewById<HorizontalScrollView>(R.id.weeklyHorizontal).scrollX to
        findViewById<ScrollView>(R.id.weeklyVertical).scrollY

    override fun onSaveInstanceState(outState: Bundle) {
        val (x, y) = returnScroll ?: currentScroll()
        outState.putInt(SCROLL_X, x)
        outState.putInt(SCROLL_Y, y)
        super.onSaveInstanceState(outState)
    }

    private fun showDetails(day: Int, course: WeeklyCourse) {
        if (!refreshing) slotResult.launch(TeacherWeeklySlotActivity.open(this, day, course))
    }

    private fun assignEmptySlot(day: Int, start: Int) {
        if (!refreshing) slotResult.launch(TeacherWeeklyPickerActivity.open(this, day, start))
    }

    private fun courseLabel(course: WeeklyCourse): String = getString(R.string.weekly_with_code, course.name,
        course.code.ifBlank { getString(R.string.weekly_no_code) })

    private fun label(value: String) = TextView(this).apply {
        text = value
        textSize = 15f
        setTextColor(UiColors.resolve(this@TeacherWeeklyScheduleActivity, R.color.ds_text_primary))
        val inset = resources.getDimensionPixelSize(R.dimen.spacing_xs)
        setPadding(0, inset, 0, inset)
    }
}
