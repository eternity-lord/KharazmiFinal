package com.example.kharazmiadmin

import android.content.Context
import java.util.Calendar
import java.util.GregorianCalendar
import java.util.Locale

internal data class TeacherHeaderTime(
    val year: Int,
    val month: Int,
    val day: Int,
    val weekday: Int,
    val clock: String,
    val nextMinuteMillis: Long,
) {
    fun dateLabel(context: Context): String = context.getString(
        R.string.main_date_format,
        context.getString(weekdays[weekday - Calendar.SUNDAY]), day,
        context.getString(months[month - 1]), year,
    )

    companion object {
        private val weekdays = intArrayOf(
            R.string.day_sunday, R.string.day_monday, R.string.day_tuesday, R.string.day_wednesday,
            R.string.day_thursday, R.string.day_friday, R.string.day_saturday,
        )
        private val months = intArrayOf(
            R.string.month_farvardin, R.string.month_ordibehesht, R.string.month_khordad, R.string.month_tir,
            R.string.month_mordad, R.string.month_shahrivar, R.string.month_mehr, R.string.month_aban,
            R.string.month_azar, R.string.month_dey, R.string.month_bahman, R.string.month_esfand,
        )

        fun read(calendar: Calendar = GregorianCalendar.getInstance()): TeacherHeaderTime {
            val (year, month, day) = JalaliUtils.gregorianToJalali(
                calendar.get(Calendar.YEAR), calendar.get(Calendar.MONTH) + 1, calendar.get(Calendar.DAY_OF_MONTH),
            )
            val clock = String.format(Locale.US, "%02d:%02d",
                calendar.get(Calendar.HOUR_OF_DAY), calendar.get(Calendar.MINUTE))
            val nextMinute = 60_000L - calendar.get(Calendar.SECOND) * 1000L - calendar.get(Calendar.MILLISECOND)
            return TeacherHeaderTime(year, month, day, calendar.get(Calendar.DAY_OF_WEEK), clock, nextMinute)
        }
    }
}
