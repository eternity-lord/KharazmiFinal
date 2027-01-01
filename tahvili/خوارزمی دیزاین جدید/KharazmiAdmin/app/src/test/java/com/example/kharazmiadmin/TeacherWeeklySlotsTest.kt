package com.example.kharazmiadmin

import org.junit.Assert.*
import org.junit.Test

class TeacherWeeklySlotsTest {
    @Test fun displayUsesNinetyMinuteBandsWithABreakAndFullFinalBand() {
        assertEquals(listOf(480, 570, 660, 750, 840, 900, 990, 1080, 1170, 1260, 1350),
            WeeklySlots.displayBoundaries)
    }

    @Test fun halfHourStartsFitEvenAtTheEdges() {
        assertEquals((480..750 step 30).toList() + (900..1260 step 30).toList(), WeeklySlots.starts)
        assertTrue(WeeklySlots.starts.all { WeeklySlots.isVisible(it, it + WeeklySlots.LENGTH) })
        assertFalse(WeeklySlots.isVisible(780, 870))
        assertTrue(WeeklySlots.isAssignable(1260, 1350))
        assertFalse(WeeklySlots.isAssignable(1290, 1380))
        assertFalse(WeeklySlots.isVisible(1290, 1380))
        assertEquals("۲۱:۰۰", WeeklySlots.clock(WeeklySlots.starts.last()))
        assertEquals("۲۲:۳۰", WeeklySlots.clock(WeeklySlots.starts.last() + WeeklySlots.LENGTH))
    }
}
