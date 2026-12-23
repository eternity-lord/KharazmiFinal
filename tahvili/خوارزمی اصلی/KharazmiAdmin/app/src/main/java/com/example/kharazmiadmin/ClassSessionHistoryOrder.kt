package com.example.kharazmiadmin

import java.util.Calendar

private val sessionClock = Regex("(\\d{1,2}):(\\d{2})(?::(\\d{2}))?")

private fun classSessionClockSeconds(time: String?): Int? {
    val clock = sessionClock.matchEntire(InputValidation.normalizeDigits(time.orEmpty())) ?: return null
    val hour = clock.groupValues[1].toInt()
    val minute = clock.groupValues[2].toInt()
    val second = clock.groupValues[3].toIntOrNull() ?: 0
    if (hour !in 0..23 || minute !in 0..59 || second !in 0..59) return null
    return hour * 3600 + minute * 60 + second
}

/** Sort for display without renumbering sessions from the report's registration order. */
internal fun classSessionsNewestFirst(sessions: List<ClassSessionHistory>): List<IndexedValue<ClassSessionHistory>> {
    data class Row(val session: IndexedValue<ClassSessionHistory>, val day: Int?, val time: Int?)

    return sessions.withIndex().map { session ->
        val day = JalaliUtils.parseProjectDate(session.value.date)?.let { date ->
            date.get(Calendar.YEAR) * 10_000 + (date.get(Calendar.MONTH) + 1) * 100 + date.get(Calendar.DAY_OF_MONTH)
        }
        Row(session, day, if (day == null) null else classSessionClockSeconds(session.value.start_time))
    }.sortedWith(compareByDescending<Row> { it.day }.thenByDescending { it.time }.thenByDescending { it.session.index })
        .map { it.session }
}
