package com.example.kharazmiadmin

import java.util.Calendar
import java.util.GregorianCalendar
import java.util.TimeZone
import org.junit.Assert.assertEquals
import org.junit.Test

class TeacherHeaderTimeTest {
    @Test fun hourAndJalaliDateRollOverTogetherAtLocalMidnight() {
        val local = GregorianCalendar(TimeZone.getTimeZone("Asia/Tehran")).apply {
            clear()
            set(2024, Calendar.MARCH, 19, 23, 59, 59)
            set(Calendar.MILLISECOND, 250)
        }
        val before = TeacherHeaderTime.read(local)
        assertEquals(TeacherHeaderTime(1402, 12, 29, Calendar.TUESDAY, "23:59", 750L), before)
        local.timeInMillis += before.nextMinuteMillis
        val after = TeacherHeaderTime.read(local)
        assertEquals(TeacherHeaderTime(1403, 1, 1, Calendar.WEDNESDAY, "00:00", 60000L), after)
    }
}
