package com.example.kharazmiadmin

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.view.ViewCompat
import kotlin.math.roundToInt

/** Day rows with a horizontal time scale. Classes keep their actual start and end positions. */
internal class TeacherWeeklyGrid(private val context: Context) {
    private val days = context.resources.getStringArray(R.array.weekly_days)
    private val fontScale = context.resources.configuration.fontScale.coerceAtLeast(1f)
    private val headerHeight = scaledDp(56)
    private val dayWidth = scaledDp(88).coerceAtMost(context.resources.displayMetrics.widthPixels / 3)
    private val laneHeight = scaledDp(84)
    private val blockWidth = scaledDp(168)
    private val bands = WeeklySlots.displayBoundaries.zipWithNext()
    private val timelineWidth = offset(WeeklySlots.LAST)

    fun render(
        grid: LinearLayout,
        dayLabels: LinearLayout,
        courses: List<WeeklyCourse>,
        select: (Int, WeeklyCourse) -> Unit,
        selectEmpty: ((Int, Int) -> Unit)? = null,
        highlighted: Pair<Int, Int>? = null
    ): List<WeeklyCourse> {
        grid.removeAllViews()
        dayLabels.removeAllViews()
        val scheduled = courses.filter { it.start_minute != null && it.end_minute != null && it.days.isNotEmpty() }
        val (visible, outside) = scheduled.partition { WeeklySlots.isVisible(it.start_minute!!, it.end_minute!!) }
        addDayLabel(dayLabels, context.getString(R.string.weekly_day), headerHeight)
        grid.addView(timeRow(headerHeight, header = true))
        days.forEachIndexed { day, name ->
            val laneEnds = mutableListOf<Int>()
            val placements = visible.filter { day in it.days }.sortedBy { it.start_minute }.map { course ->
                val lane = laneEnds.indexOfFirst { it <= course.start_minute!! }.takeIf { it >= 0 } ?: laneEnds.size
                if (lane == laneEnds.size) laneEnds.add(course.end_minute!!) else laneEnds[lane] = course.end_minute!!
                course to lane
            }
            val height = laneHeight * laneEnds.size.coerceAtLeast(1)
            addDayLabel(dayLabels, name, height)
            val row = timeRow(height, onBand = { start, end ->
                if (selectEmpty != null && WeeklySlots.isAssignable(start, end) && scheduled.none { course ->
                        day in course.days && course.start_minute!! < end && start < course.end_minute!!
                    }) {
                    { selectEmpty(day, start) }
                } else null
            }, dayName = name)
            placements.forEach { (course, lane) ->
                val start = course.start_minute!!
                val end = course.end_minute!!
                val time = interval(start, end)
                val code = course.code.ifBlank { context.getString(R.string.weekly_no_code) }
                val cell = text(course.name).apply {
                    maxLines = 3
                    ellipsize = TextUtils.TruncateAt.END
                    setPadding(dp(4), 0, dp(4), 0)
                    contentDescription = context.getString(R.string.weekly_cell_accessibility, name, course.name, code, time)
                    val normal = RippleDrawable(ColorStateList.valueOf(color(R.color.ds_ripple)),
                        box(R.color.ds_bg_surface_2, R.color.ds_accent, dp(8)), null)
                    if (highlighted == (day to course.id)) {
                        background = RippleDrawable(ColorStateList.valueOf(color(R.color.ds_ripple)),
                            box(R.color.ds_bg_surface_3, R.color.ds_accent, dp(8), dp(3)), null)
                        postDelayed({ background = normal }, 2200)
                    } else background = normal
                    isFocusable = true
                    setOnClickListener { select(day, course) }
                }
                row.addView(cell, positioned(
                    (offset(end) - offset(start) - dp(4)).coerceAtLeast(1), laneHeight - dp(4),
                    offset(start) + dp(2), lane * laneHeight + dp(2)
                ))
            }
            grid.addView(row)
        }
        return outside
    }

    fun interval(start: Int, end: Int): String = context.getString(R.string.weekly_interval,
        WeeklySlots.clock(start), WeeklySlots.clock(end))

    private fun addDayLabel(container: LinearLayout, label: String, height: Int) {
        container.addView(text(label).apply {
            background = box(R.color.ds_bg_surface_2)
            ViewCompat.setAccessibilityHeading(this, true)
        }, LinearLayout.LayoutParams(dayWidth, height))
    }

    private fun timeRow(
        height: Int, header: Boolean = false, dayName: String = "", onBand: ((Int, Int) -> (() -> Unit)?)? = null
    ): FrameLayout {
        val row = FrameLayout(context).apply {
            layoutParams = LinearLayout.LayoutParams(timelineWidth, height)
        }
        for ((start, end) in bands) {
            val rest = start == WeeklySlots.BREAK
            val label = when {
                header && rest -> "${interval(start, end)}\n${context.getString(R.string.weekly_break)}"
                header -> interval(start, end)
                else -> ""
            }
            row.addView(text(label).apply {
                background = box(when {
                    rest -> R.color.ds_bg_surface_3
                    header -> R.color.ds_bg_surface_2
                    else -> R.color.ds_bg_surface
                })
                val selectSlot = onBand?.invoke(start, end)
                when {
                    header -> ViewCompat.setAccessibilityHeading(this, true)
                    selectSlot != null -> {
                        contentDescription = context.getString(R.string.weekly_empty_slot_accessibility, dayName, interval(start, end))
                        background = RippleDrawable(ColorStateList.valueOf(color(R.color.ds_ripple)), background, null)
                        isFocusable = true
                        setOnClickListener { selectSlot() }
                    }
                    else -> importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                }
            }, positioned(offset(end) - offset(start), height, offset(start)))
        }
        return row
    }

    private fun positioned(width: Int, height: Int, start: Int, top: Int = 0) =
        FrameLayout.LayoutParams(width, height, Gravity.TOP or Gravity.START).apply {
            marginStart = start
            topMargin = top
        }

    private fun offset(minute: Int) = ((minute - WeeklySlots.FIRST) * blockWidth / WeeklySlots.LENGTH.toFloat()).roundToInt()
    private fun color(res: Int) = UiColors.resolve(context, res)
    private fun box(fill: Int, stroke: Int = R.color.ds_border, radius: Int = 0, strokeWidth: Int = dp(1)) = GradientDrawable().apply {
        setColor(color(fill))
        setStroke(strokeWidth, color(stroke))
        cornerRadius = radius.toFloat()
    }

    private fun text(label: String) = TextView(context).apply {
        text = label
        gravity = Gravity.CENTER
        setTextColor(color(R.color.ds_text_primary))
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
    }

    private fun scaledDp(value: Int) = (dp(value) * fontScale).roundToInt()
    private fun dp(value: Int) = (value * context.resources.displayMetrics.density).roundToInt()
}
