package com.example.kharazmiadmin

import org.junit.Assert.*
import org.junit.Test

class TeacherWeeklySlotsTest {
    @Test fun halfHourStartsFitEvenAtTheEdges() {
        assertEquals((480..750 step 30).toList() + (900..1230 step 30).toList(), WeeklySlots.starts)
        assertTrue(WeeklySlots.starts.all { WeeklySlots.isVisible(it, it + WeeklySlots.LENGTH) })
        assertFalse(WeeklySlots.isVisible(780, 870))
        assertFalse(WeeklySlots.isVisible(1260, 1350))
        assertEquals("۲۰:۳۰", WeeklySlots.clock(WeeklySlots.starts.last()))
        assertEquals("۲۲:۰۰", WeeklySlots.clock(WeeklySlots.starts.last() + WeeklySlots.LENGTH))
    }
}
