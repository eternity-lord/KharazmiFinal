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

/** A half-hour grid with 90-minute blocks. Old overlapping classes get independent lanes. */
internal class TeacherWeeklyGrid(private val context: Context) {
    private val days = context.resources.getStringArray(R.array.weekly_days)
    private val rowHeight = dp(42)
    private val slotCount = (WeeklySlots.LAST - WeeklySlots.FIRST) / WeeklySlots.STEP
    private val headerHeight = dp(48)
    private val rulerWidth = dp(76)
    private val laneWidth = dp(144)

    fun render(grid: LinearLayout, courses: List<WeeklyCourse>, select: (WeeklyCourse) -> Unit): List<WeeklyCourse> {
        grid.removeAllViews()
        val scheduled = courses.filter { it.start_minute != null && it.end_minute != null && it.days.isNotEmpty() }
        val (visible, outside) = scheduled.partition { WeeklySlots.isVisible(it.start_minute!!, it.end_minute!!) }
        grid.addView(column(context.getString(R.string.weekly_hour), rulerWidth, ruler = true))
        days.forEachIndexed { day, name ->
            val laneEnds = mutableListOf<Int>()
            val placements = visible.filter { day in it.days }.sortedBy { it.start_minute }.map { course ->
                val lane = laneEnds.indexOfFirst { it <= course.start_minute!! }.takeIf { it >= 0 } ?: laneEnds.size
                if (lane == laneEnds.size) laneEnds.add(course.end_minute!!) else laneEnds[lane] = course.end_minute!!
                course to lane
            }
            val column = column(name, laneWidth * laneEnds.size.coerceAtLeast(1), ruler = false)
            placements.forEach { (course, lane) ->
                val start = course.start_minute!!
                val end = course.end_minute!!
                val time = interval(start, end)
                val code = course.code.ifBlank { context.getString(R.string.weekly_no_code) }
                val label = context.getString(R.string.weekly_cell, time, course.name, code)
                val short = offset(end) - offset(start) < rowHeight * 2
                val cell = text(label, Gravity.CENTER).apply {
                    if (short) text = context.getString(R.string.weekly_with_code, course.name, code)
                    maxLines = if (short) 1 else 5
                    ellipsize = TextUtils.TruncateAt.END
                    setPadding(dp(4), 0, dp(4), 0)
                    contentDescription = context.getString(R.string.weekly_cell_accessibility, name, course.name, code, time)
                    background = RippleDrawable(ColorStateList.valueOf(color(R.color.ds_ripple)),
                        box(R.color.ds_bg_surface_2, R.color.ds_accent, dp(8)), null)
                    isFocusable = true
                    setOnClickListener { select(course) }
                }
                column.addView(cell, FrameLayout.LayoutParams(laneWidth - dp(4),
                    (offset(end) - offset(start) - dp(2)).coerceAtLeast(1), Gravity.TOP or Gravity.START).apply {
                    marginStart = lane * laneWidth + dp(2)
                    topMargin = headerHeight + offset(start) + dp(1)
                })
            }
            grid.addView(column)
        }
        return outside
    }

    fun interval(start: Int, end: Int): String = context.getString(R.string.weekly_interval,
        WeeklySlots.clock(start), WeeklySlots.clock(end))

    private fun column(title: String, width: Int, ruler: Boolean): FrameLayout {
        val frame = FrameLayout(context).apply {
            layoutParams = LinearLayout.LayoutParams(width, headerHeight + (slotCount + 1) * rowHeight)
        }
        val header = text(title, Gravity.CENTER).apply {
            background = box(R.color.ds_bg_surface_2)
            ViewCompat.setAccessibilityHeading(this, true)
        }
        frame.addView(header, FrameLayout.LayoutParams(width, headerHeight))
        for (slot in 0..slotCount) {
            val time = WeeklySlots.FIRST + slot * WeeklySlots.STEP
            val rest = time in WeeklySlots.BREAK until WeeklySlots.AFTERNOON
            val label = when {
                ruler -> WeeklySlots.clock(time)
                time == WeeklySlots.BREAK -> context.getString(R.string.weekly_break)
                else -> ""
            }
            frame.addView(text(label, Gravity.CENTER).apply {
                background = box(if (rest) R.color.ds_bg_surface_3 else R.color.ds_bg_surface)
                if (label.isEmpty()) importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                if (ruler) textDirection = View.TEXT_DIRECTION_LTR
            }, FrameLayout.LayoutParams(width, rowHeight).apply { topMargin = headerHeight + slot * rowHeight })
        }
        return frame
    }

    private fun offset(minute: Int) = ((minute - WeeklySlots.FIRST) * rowHeight / WeeklySlots.STEP.toFloat()).roundToInt()
    private fun color(res: Int) = UiColors.resolve(context, res)
    private fun box(fill: Int, stroke: Int = R.color.ds_border, radius: Int = 0) = GradientDrawable().apply {
        setColor(color(fill))
        setStroke(dp(1), color(stroke))
        cornerRadius = radius.toFloat()
    }

    private fun text(label: String, align: Int) = TextView(context).apply {
        text = label
        gravity = align
        setTextColor(color(R.color.ds_text_primary))
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
    }

    private fun dp(value: Int) = (value * context.resources.displayMetrics.density).roundToInt()
}
